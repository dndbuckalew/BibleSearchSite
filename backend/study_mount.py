"""Optional, authenticated, policy-controlled production reader."""
import hashlib,os
from types import SimpleNamespace
from fastapi import Depends,Request,HTTPException

def mount(host):
    if os.getenv('BTA_LOCAL_ROUTING')=='1':raise RuntimeError('Retired local routing')
    if os.getenv('BTA_STUDY_ENABLED')!='1' or os.getenv('FLY_APP_NAME')!='biblesearchsite':return False
    if not hasattr(host.state,'require_reader_session'):return False
    try:
        from backend.study_catalog import Catalog,enabled
        if not enabled():return False
        from backend.integration import compose
        import httpx
        catalog=Catalog()
        async def session(request:Request,user=Depends(host.state.require_reader_session)):
            bearer=request.headers.get('authorization','')
            if not bearer:raise HTTPException(401)
            uid=str(user.id)
            principal=hashlib.sha256((uid+'|'+bearer).encode()).hexdigest()
            async def renew():
                transport=httpx.ASGITransport(app=host)
                headers={'Authorization':bearer}
                async with httpx.AsyncClient(transport=transport,base_url='http://testserver',trust_env=False) as local:
                    response=await local.get('/accounts/me',headers=headers)
                    return response.status_code==200 and str(response.json().get('id'))==uid
            return SimpleNamespace(id=principal,revalidate=renew)
        child=compose(session,catalog,lambda key:enabled() and len(key)==64)
    except Exception as error:
        host.state.study_error=type(error).__name__
        print("Study mount unavailable", host.state.study_error, flush=True)
        return False
    host.include_router(child.router)
    host.state.studies=child.state.studies
    print("Study catalog mounted RC1.1", flush=True)
    return True
