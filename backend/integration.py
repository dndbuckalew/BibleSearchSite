"""Local study composition. The host supplies account authentication and decisions."""
from fastapi import FastAPI,Depends,Request
from backend.api import query,results
from backend.studies import Studies,install,safe
from backend.models.query_models import ResultsRequest
import time,secrets,threading
from backend.models.query_models import QueryRequest
import os,contextlib

def compose(authenticate, catalog, allowed):
    studies=Studies(catalog,allowed)
    @contextlib.asynccontextmanager
    async def lifespan(app):
        try:yield
        finally:studies.close()
    app=FastAPI(lifespan=lifespan)
    gate=install(app,studies,authenticate)
    # Bind execution authority to a single account and query, including replays.
    issued={}
    guard=threading.RLock()
    if studies:
        @app.post('/api/query',dependencies=[gate])
        def prepare(req:QueryRequest,request:Request):
            user=request.state.study_user
            with guard:
                root=studies.start_query(user,req.parent_execution,req.question)
                issued.pop(user,None)
                now=time.monotonic()
                for key in list(issued):
                    if issued[key][0]<=now:
                        studies.invalidate(key)
                        issued.pop(key)
                ticket=secrets.token_hex(16)
                if len(issued)<32:
                    issued[user]=(now+240,ticket,None)
            try:
                result=query.handle_query(req)
            except Exception:
                with guard:
                    if issued.get(user,(None,None))[1]==ticket:studies.invalidate(user)
                raise
            if result.execution_payload and not result.crisis_detected and safe(req.question):
                with guard:
                    if user in issued and issued[user][1]==ticket:
                        issued[user]=(now+240,(ticket,root),result.execution_payload['binding'])
            return result
    async def scope_results(req:ResultsRequest,request:Request):
        if studies:
            user=request.state.study_user
            with guard:
                deadline,_,signature=issued.get(user,(0,None,None))
                if not signature or signature!=req.execution_payload.get('binding') or deadline<=time.monotonic():
                    del request.state.study_user
                else:
                    # Recheck the issuance generation after signed verification, under
                    # the same lock used when a newer question revokes the old render.
                    expected=issued[user]
                    def begin_verified(question):
                        with guard:
                            if issued.get(user)!=expected or time.monotonic()>=deadline:
                                return None
                            return studies.begin(user,question,expected[1][1])
                    request.state.begin_verified=begin_verified
    for route in query.router.routes:
        from fastapi import APIRouter
        if studies and 'POST' in route.methods:continue
        one=APIRouter()
        one.routes.append(route)
        app.include_router(one,dependencies=[gate] if 'POST' in route.methods else [])
    app.include_router(results.router,dependencies=[gate,Depends(scope_results)] if studies else [gate])
    return app
