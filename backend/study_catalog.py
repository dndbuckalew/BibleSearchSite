"""Read-only, version-bound BTA reader. No dependency on development workspaces."""
import hashlib,os,sqlite3,contextlib,json,threading
from pathlib import Path
from backend.dynamic import Expanded
from backend.services.scripture_selection import LOCAL
ROOT=Path('/data/accounts/content-rc11-877ff76')
PIN='5a8ce77670f547b0b3eb296bb57f8da5b33fa440763a8257f7b4d40f38e9d799'
WORKS=frozenset(('MHC','JFB','Wesley','Clarke','Barnes','TDavid'))

HISTORICAL=frozenset(('MHC','JFB','Wesley','Clarke','Barnes','TDavid'))
READER_PIN=os.getenv('BTA_ELIGIBLE_READER_SHA256','')

def enabled():
    return (os.getenv('FLY_APP_NAME')=='biblesearchsite' and os.getenv('BTA_PUBLIC_WEB_ACCOUNTS')=='1'
        and os.getenv('BTA_STUDY_ENABLED')=='1' and os.getenv('BTA_REQUIRE_READER_SESSION','1')=='1'
        and os.getenv('BTA_LOCAL_ACCOUNT_TESTS')!='1' and os.getenv('BTA_STAGE_ACCOUNT_PREVIEW')!='1')

class Catalog:
    def __init__(self):
        self.path=ROOT/'coverage.sqlite'
        self.policy=Path(os.environ['BTA_STUDY_POLICY'])
        if self.policy != ROOT/'reader-policy.json' or self.policy.is_symlink():
            raise ValueError('Expected backend policy')
        self.closed=threading.Event()
        self.stamp=self.version()
        with self.path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=PIN:raise ValueError('Catalog revision')
        if LOCAL['dataset_revision']!='8b330654ade69f7c96268c761da18dc83a1f49b7':raise ValueError('Edition changed')
        self.reader=None
        if os.getenv('BTA_READER_SQLITE'):
            p=Path(os.environ['BTA_READER_SQLITE'])
            if p!=ROOT/'eligible.sqlite' or p.is_symlink():
                raise ValueError('Expected immutable release projection')
            with p.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=READER_PIN:raise ValueError('Reader revision')
            with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)) as release:
                self.published=frozenset(row[0] for row in release.execute(
                    'select distinct work_id from reader_presentation'))
            self.reader=p
            self.reader_stamp=self.file_stamp(p)
        self.decision=Expanded(self)
        with contextlib.closing(self.connect()) as db:
            self.canon={f"{name} {ch}:{v}":(book,ch,int(v)) for name,book,ch,v in db.execute(
                'select book_name,book_code,chapter_number,verse_label from scripture_presentation')}
        self.permissions()
    def version(self):
        st=self.path.stat()
        return (st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns)
    def available(self):
        if not enabled() or self.closed.is_set() or self.stamp!=self.version():return frozenset()
        return self.permissions()[0]
    @staticmethod
    def file_stamp(p):
        st=p.stat()
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns
    def permissions(self):
        raw=self.policy.read_bytes()
        data=json.loads(raw)
        if data['revision']!=PIN or not isinstance(data['metadata'],list):raise PermissionError()
        works=frozenset(data['metadata'])
        if not works<=WORKS:raise PermissionError()
        if set(data)=={'revision','metadata'}:return works,frozenset(),frozenset()
        if set(data)!={'revision','metadata','reader','display','pdf'} or data['reader']!=READER_PIN:
            raise PermissionError()
        if self.reader is None or self.file_stamp(self.reader)!=self.reader_stamp:raise PermissionError()
        if not all(isinstance(data[k],list) for k in ('display','pdf')):raise PermissionError()
        display,pdf=map(frozenset,(data['display'],data['pdf']))
        if not pdf<=display<=works<=HISTORICAL or not display<=self.published:raise PermissionError()
        return works,display,pdf
    def authorize_event(self,work,event):
        if not enabled() or self.closed.is_set() or self.stamp!=self.version():raise PermissionError()
        works,display,pdf=self.permissions()
        if work not in works:raise PermissionError()
        if event.get('text') and work not in display:raise PermissionError()
        if event.get('canSave') and work not in pdf:raise PermissionError()

    def reading(self,hit):
        work=hit['work_id']
        _,display,pdf=self.permissions()
        if work not in display:return {}
        with contextlib.closing(sqlite3.connect(self.reader.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            extra=',pdf_allowed,attribution_text,license_code'
            row=db.execute('select commentary_text,version,url'+extra+''' from reader_presentation
                where presentation_id=? and work_id=? and source_entry=? and source_digest=? and citation_text=?''',
                tuple(hit[k] for k in ('presentation_id','work_id','source_entry','source_digest','citation_text'))).fetchone()
        if not row:return {}
        text,version,url,pdf_allowed,attribution,license_code=row
        if hashlib.sha256(text.encode('utf8')).hexdigest()!=hit['source_digest']:raise PermissionError()
        return dict(text=text,version=version,url=url,canSave=bool(pdf_allowed and work in pdf),credit=" · ".join(filter(None,(attribution,license_code))))
    def connect(self):
        if self.version()!=self.stamp:raise ValueError('Catalog changed')
        db=sqlite3.connect(self.path.as_uri()+'?mode=ro&immutable=1',uri=True)
        db.row_factory=sqlite3.Row
        return db
    def query(self,ref,work):
        if work not in self.available():raise PermissionError()
        b,ch,v=ref
        with contextlib.closing(self.connect()) as db:
            return db.execute("""select * from coverage where work_id=? and book_code=? and chapter_number=?
                and verse_start<=? and verse_end>=? order by case relationship_type when 'PRIMARY' then 0 else 1 end,
                verse_end-verse_start,presentation_id""",(work,b,ch,v,v)).fetchall()
    def select(self,doc,work,ref):
        d=self.decision
        tier,proof=d(doc['question'],doc['context'],ref,work,PIN)
        if tier==3 and proof is None:return 'missing',None,{}
        if tier not in (0,1,2) or proof['work']!=work or proof['reference']!=' '.join(map(str,ref)):
            raise PermissionError()
        hit,=[row for row in self.query(ref,work) if
            (row['source_entry'],row['source_revision'],row['source_digest'],row['source_reference'])==
            (proof['entry'],proof['edition'],proof['digest'],proof['span'])]
        if tier!=2 and hit['relationship_type']!='PRIMARY':raise PermissionError()
        status='passage' if d.direct(doc['question'],ref) else ('support' if tier==2 else 'primary')
        return status,hit['citation_text'],self.reading(hit)
    def stop(self):
        self.closed.set()
