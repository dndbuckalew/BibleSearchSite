"""Explicit development composition. Policy-controlled historical readings."""
import asyncio, json, secrets, threading, time
from concurrent.futures import ThreadPoolExecutor
from fastapi import Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from backend.services.crisis_detector import detect_crisis
from backend.tier0_detection import detect_tier0
from backend.services.scripture_selection import LOCAL,signature

def safe(question):
    return not detect_crisis(question)[0] and not detect_tier0(question.lower()).crisis_type

class Choice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    render: str = Field(min_length=48,max_length=48)
    work: str | None = Field(default=None,max_length=64)

class Studies:
    def __init__(self, catalog, allowed):
        self.lock = threading.RLock()
        self.docs = {}
        self.current = {}
        self.allowed = allowed
        self.canon = catalog.canon
        self.catalog = catalog
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.capacity = threading.BoundedSemaphore(4)


    def close(self):
        self.catalog.stop()
        self.pool.shutdown(wait=False,cancel_futures=True)
        with self.lock:
            self.docs.clear()
            self.current.clear()

    def invalidate(self, user):
        with self.lock:
            self.current.pop(user,None)
            self.docs = {i:x for i,x in self.docs.items() if x[1]['account']!=user}

    def start_query(self,user,parent,question):
        # Only the account's own unexpired render may be kept for a verse link.
        with self.lock:
            original=None
            if parent and safe(question) and self.allowed(user):
                verse=self.canon.get(question)
                for expiry,doc in self.docs.values():
                    if (expiry>time.monotonic() and doc['account']==user
                        and doc.get('binding')==parent.get('binding') and verse in doc['references']):
                        original=doc.get('root') or doc['id']
                        break
            self.current.pop(user,None)
            self.docs={i:x for i,x in self.docs.items() if x[1]['account']!=user
                       or (i==original and x[0]>time.monotonic())}
            return original

    def begin(self,user,question,root=None):
        if root is None:self.invalidate(user)
        if not safe(question) or not self.allowed(user):
            self.invalidate(user)
            return None
        with self.lock:
            if len(self.current)>=32:
                return None
            ticket=secrets.token_hex(24)
            self.current[user]=(ticket,root)
            self.docs={i:x for i,x in self.docs.items() if x[1]['account']!=user or i==root}
            return ticket

    def remember(self,user,ticket,payload,response):
        q=payload['question']
        if (not ticket or not safe(q) or not self.allowed(user) or payload.get('want_commentary')
            or response.escalation_level or response.scripture_issues or response.commentary
            or response.scripture_provenance!=LOCAL or not response.context
            or not response.summary or not response.reflection or not 1<=len(response.verses)<=32):
            return {}
        if not self.catalog.available():return {}
        refs=tuple(self.canon[x.reference] for x in response.verses)
        context='\n\n'.join(x for x in [response.context,response.context_exploration] if x)
        with self.lock:
            current,root=self.current.get(user,(None,None))
            if current!=ticket:
                return {}
            rid=secrets.token_hex(24)
            doc=dict(root=root,binding=signature(payload),account=user,id=rid,question=q,context=context,references=refs,
                     revision=LOCAL['dataset_revision'],edition='kjv',policy='historical-reader-v1',
                     type='scripture',crisis=False)
            self.docs[rid]=(time.monotonic()+240,doc)
            return {'studyId':rid}

    def resolve(self,user,rid):
        with self.lock:
            expiry,doc=self.docs[rid]
            if expiry<=time.monotonic() or doc['account']!=user or not self.allowed(user):
                raise PermissionError()
            return doc.copy()

    def events(self,user,choice,stop):
        doc=self.resolve(user,choice.render)
        if choice.work is None:
            yield dict(status='cards',works=sorted(self.catalog.available()))
            return
        for index,ref in enumerate(doc['references']):
            if stop.is_set():return
            if self.resolve(user,choice.render)!=doc:raise PermissionError()
            status,credit,reading=self.catalog.select(doc,choice.work,ref)
            yield dict(status=status,index=index,source=credit,**reading)
        yield dict(status='complete')

    async def stream(self,user,choice,renew=None):
        end=time.monotonic()+30
        stop=threading.Event()
        it=self.events(user,choice,stop)
        try:
            while True:
                if not self.capacity.acquire(False):raise TimeoutError()
                try:
                    future=self.pool.submit(next,it,None)
                except Exception:
                    self.capacity.release()
                    raise
                future.add_done_callback(lambda f:self.capacity.release())
                event=await asyncio.wait_for(asyncio.wrap_future(future),max(0,end-time.monotonic()))
                if event is None:return
                if renew is None or await asyncio.wait_for(renew(),max(0,end-time.monotonic())) is not True:
                    self.invalidate(user)
                    raise PermissionError()
                self.resolve(user,choice.render)
                active=self.catalog.available()
                if choice.work is not None:self.catalog.authorize_event(choice.work,event)
                if event['status']=='cards':
                    event['works']=[w for w in event['works'] if w in active]
                yield json.dumps(event)+'\n'
        except Exception:
            yield '{"status":"clear"}\n'
        finally:
            stop.set()
            try:it.close()
            except ValueError:pass

def install(app,studies,authenticate):
    """Call before including the host results router. Authentication is host-owned."""
    async def account(request: Request, principal=Depends(authenticate)):
        if not getattr(principal,'id',None):raise HTTPException(401)
        request.state.study_user=str(principal.id)
        request.state.study_renew=getattr(principal,"revalidate",None)
        return request.state.study_user
    app.state.studies=studies
    @app.post('/api/study')
    async def study(request:Request,choice:Choice,user=Depends(account)):
        return StreamingResponse(studies.stream(user,choice,request.state.study_renew),media_type='application/x-ndjson',
                                 headers={'Cache-Control':'no-store'})
    return Depends(account)
