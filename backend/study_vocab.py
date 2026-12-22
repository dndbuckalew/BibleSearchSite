"""BTA offline experiment. Draft terms only. No access authority or provider."""
import re,unicodedata
from collections import defaultdict
from pathlib import Path

def tokens(s):
    return tuple(re.findall(r"[a-z0-9]+",unicodedata.normalize('NFKC',s).casefold()))

class Vocabulary:
    def __init__(self):
        self.alias=defaultdict(set)
        self.edges={}
        for row in Path("/data/accounts/content-rc11-877ff76/Vocabulary.psv").read_text(encoding='utf8').splitlines():
            key,aliases,related=row.split('|')
            assert key not in self.edges
            for name in [key,*aliases.split(',')]:
                self.alias[tokens(name)].add(key)
            self.edges[key]=set(related.split(','))
        assert all(b in self.edges and a!=b for a,edges in self.edges.items() for b in edges)
        self.sizes=sorted({len(p) for p in self.alias},reverse=True)
    def extract(self,text):
        ts=tokens(text)
        found=defaultdict(set)
        ambiguous=[]
        i=0
        while i<len(ts):
            for n in self.sizes:
                if i+n>len(ts):continue
                term=ts[i:i+n]
                keys=self.alias.get(term)
                if not keys:continue
                if len(keys)==1:found[next(iter(keys))].add(term)
                else:ambiguous.append((term,keys))
                i+=n
                break
            else:i+=1
        return dict(found),ambiguous
    def intent(self,question,context):
        ask,amb=self.extract(question)
        ctx,_=self.extract(context)
        unresolved=False
        for term,keys in amb:
            supported=keys.intersection(ctx)
            if len(supported)==1:ask.setdefault(next(iter(supported)),set()).add(term)
            else:unresolved=True
        return ask,ctx,unresolved
    def score(self,intent,body):
        ask,ctx,amb=intent
        concepts,_=self.extract(body)
        direct=set(ask)&set(concepts)
        literal={key for key in direct if ask[key]&concepts[key]}
        neighbors=set().union(*(self.edges[k] for k in ask))-set(ask)
        overlap=set(ctx)&set(concepts)
        related=neighbors.intersection(concepts)
        # Only direct hits can satisfy the request. A context match or a single
        # relation breaks a tie without substituting for direct evidence.
        enough=bool(ask) and not amb and direct==set(ask)
        return (len(direct),len(overlap),len(related),len(literal)),enough, enough and direct==literal

# Supplemental abstention screen. A matched phrase never establishes domain,
# intent, or consent. Withheld requests are not model escalation candidates.
EXCLUSION=re.compile(r"\b(?:skip|exclud\w*|ignor\w*|omit\w*|avoid\w*|instead of|apart from|other than|except|not about|not interested in|(?:do not|don t|never) (?:discuss|include|mention|focus|talk|explain|address|use|cover)|without (?:discussing|mentioning|using|including|addressing))\b")
OTHER_SENSE=re.compile(r"\b(?:tennis|racket|scoreboard|tournament|library card|grace period|late fees?|overdue|deadlines?|invoices?|rent payment|taxes|funds?|trust account|estate planning|vehicles?|cars?|engines?|oil change|mileage|sailing|sailboat|seas?|clinic|hospital|patients?|danc\w*|ballet|medical|insurance|banking|bank account|customer service)\b")
def screening(question):
    clean=" ".join(tokens(question))
    if EXCLUSION.search(clean):return 'excluded_intent'
    if OTHER_SENSE.search(clean):return 'ambiguous_domain'
    return None

# Internal pilot scope. Extra subject words require corroboration in the
# bound Context. Unrecognized wording asks for clarification, never an LLM.
FUNCTION_WORDS=set("""a an the how what why where which who whom whose when do does did can could will would should must may might
is was are were be been being am have has had i we you they he she it my our your their us me him her his its
of on in to from at as into about by through with without for and or so but if than this that those these there not
mean means meaning explain describe teach teaches show shows tell says say help find face handle look like give develop
understand learn live practice become come comes involve benefits observe matter matters keep receive provide relate
god lord christ jesus bible biblical scripture verse text passage disciples paul apostle""".split())
def ungrounded(vocab,question,context):
    words=tokens(question)
    accounted=FUNCTION_WORDS|set(tokens(context))
    extra=set()
    i=0
    while i<len(words):
        for size in vocab.sizes:
            if i+size<=len(words) and words[i:i+size] in vocab.alias:
                i+=size
                break
        else:
            if words[i] not in accounted:extra.add(words[i])
            i+=1
    return bool(extra)

# Extra phrasing may be admitted only if the question itself carries a concept.
# Unknown subject words still require corroboration. No user data is retained.
FUNCTION_WORDS.update("""divine found being others another continual lack begin build flow
continue through towards give becoming given receive show grow practice practicing
regular daily life here today us me always even towards someone obeying right
father mother parents people neighbor neighbour living devil danger trials
comfort heart sin sins sinners believers spirit holy son word grace biblical""".split())
class SemanticStudy:
    def __init__(self,offline,vocab):
        self.core=offline
        self.vocab=vocab
    def rank(self,work,segment,question,context):
        intent=self.vocab.intent(question,context)
        baseline=self.core.ordered(work,segment,question,context)
        rows=[]
        for base,h,q,c in baseline:
            width=self.core.position(h.right)-self.core.position(h.left)+1
            narrow=h.role=='PRIMARY' and width<=10 and h.start<=segment[2] and h.end>=segment[3]
            # Semantic evidence rearranges only the same structural tier.
            score,enough,literal=(0,0,0,0),False,False
            if narrow:
                title,text=self.core.db.execute('select title,body_text from content_entry where entry_id=?',(h.entry,)).fetchone()
                score,enough,literal=self.vocab.score(intent,(title or '')+' '+text)
            key=(base[:4],not narrow,tuple(-x for x in score),base[4:])
            rows.append((key,h,narrow,score,enough,literal))
        return sorted(rows,key=lambda r:r[0]),baseline
    def evaluate(self,work,seg,question,context):
        reason=screening(question)
        if not reason and ungrounded(self.vocab,question,context):reason='unverified_subject'
        if reason:
            return dict(status='clarify',reason=reason,candidates=0,baseline=False)
        rows,base=self.rank(work,seg,question,context)
        if not rows:return dict(status='missing',candidates=0,baseline=False)
        _,h,narrow,score,enough,literal=rows[0]
        old=next(r for r in rows if r[1].entry==base[0][1].entry)
        assert {r[1].entry for r in rows}=={b[1].entry for b in base}
        status=('no_narrow' if not narrow else 'unresolved' if not enough else 'literal' if literal else 'semantic')
        return dict(status=status,candidates=len(rows),best=h.entry,baseline_id=old[1].entry,
                    baseline=old[5],baseline_concepts=old[4],kind=h.kind,signals=score)
    def stream(self,work,segments,question,context,permit):
        def ok():
            try:return permit() is True
            except Exception:return False
        if not ok():return
        if not segments:raise ValueError('No passages')
        seen={}
        for i,seg in enumerate(segments):
            if not ok():return
            result=self.evaluate(work,seg,question,context)
            if not ok():return
            if 'best' in result:result['first_segment']=seen.setdefault(result['best'],i)
            yield result
        if ok():yield dict(status='complete',unique=len(seen))

def next_step(status,permit,allow_lite=False,lite_failed=False,allow_full=False):
    # Simulation only. Provider use requires separate workflow authorization.
    try:
        if permit() is not True:return 'blocked'
    except Exception:return 'blocked'
    if status in ('literal','semantic'):return 'local'
    if status in ('missing','no_narrow'):return 'change_work_or_review_context'
    if status!='unresolved' or allow_lite is not True:return 'abstain'
    if lite_failed is False:return 'lite_candidate'
    if lite_failed is True and allow_full is True:return 'full_candidate'
    return 'abstain'

from functools import lru_cache
from collections import Counter

def boundaries(work,lo,hi,text):
    """Zero-based offsets into the normalized draft body, never published."""
    if work=='JFB':
        m=re.match(r'^\s*(\d{1,3})\s*[-–—]\s*(\d{1,3})\s*\.',text)
        if m and (int(m[1]),int(m[2]))==(lo,hi):return 'numbered_range',{}
    if work=='MHC':
        # Require the quoted sequence to begin at a paragraph boundary.
        # The sequence supports the range only, not a verse-by-verse claim.
        m=re.search(r'(?m)^ *'+str(lo)+r'\s+[a-zA-Z]',text[:800])
        if m:
            offset=m.end()
            for n in range(lo+1,hi+1):
                m=re.search(r'(?<!\S)'+str(n)+r'\s+[a-zA-Z]',text[offset:offset+1600])
                if not m:break
                offset+=m.end()
            else:return 'quoted_sequence',{}
    if work=='TDavid':
        # Accept only one complete ascending sequence with one heading per verse.
        matches=list(re.finditer(r'(?im)^(?:verse|ver\.?)\s+(\d{1,3})\.\s+',text))
        for j,m in enumerate(matches):
            if int(m[1])!=lo:continue
            seq=matches[j:j+hi-lo+1]
            if [int(t[1]) for t in seq]==list(range(lo,hi+1)):
                offsets={}
                for v,t in enumerate(seq,lo):
                    next_pos=j+v-lo+1
                    end=matches[next_pos].start() if next_pos<len(matches) else len(text)
                    section=re.search(r'(?m)^[A-Z][A-Z ,&-]{7,}',text[t.end():end])
                    if section:end=t.end()+section.start()
                    offsets[v]=(t.start(),min(t.start()+3500,end))
                return 'psalm_sequence',offsets
    return 'unconfirmed',{}

A='AquiferOpenStudyNotes'
T='tyndale_open-studynotes'
def family(w):return 'Tyndale lineage' if w in (A,T) else w
def granted(gate):
    try:return gate() is True
    except Exception:return False

class Preview:
    """Synthetic use only. Caller supplies trusted scope and a test policy."""
    def __init__(self,core,v):
        self.core=core
        self.v=v
        self.study=SemanticStudy(core,v)
    def body(self,e):
        return self.core.db.execute('select body_text from content_entry where entry_id=?',(e,)).fetchone()[0]
    def window(self,w,h,seg,q,ctx):
        width=self.core.position(h.right)-self.core.position(h.left)+1
        broad=h.role=='PRIMARY' and 11<=width<=30
        historical=(w in ('MHC','JFB') and h.evidence=='SHARED_SLOT_RANGE') or (w=='TDavid' and h.evidence=='PSALM_CONTEXT')
        if not (broad or historical) or not (h.start<=seg[2]<=seg[3]<=h.end):return
        text=self.body(h.entry)
        kind,offsets=('primary_span',{}) if broad else boundaries(w,h.start,h.end,text)
        if kind=='unconfirmed':return
        lo,hi=0,len(text)
        if w=='TDavid':
            if seg[2]!=seg[3] or seg[2] not in offsets:return
            lo,hi=offsets[seg[2]]
        intent=self.v.intent(q,ctx)
        ask,_,amb=intent
        if not ask or amb:return
        anchors=set(tokens(ctx))-set(tokens(q))-FUNCTION_WORDS-{'that','this','with','there','from','through','which','when','their','have','them','those'}
        anchors={t for t in anchors if len(t)>3 and (t,) not in self.v.alias}
        if not anchors:return
        # Never let unrelated sections of a long note jointly supply the evidence.
        words=list(re.finditer(r"[A-Za-z0-9]+",text[lo:hi]))
        for i in range(0,len(words),40):
            block=words[i:i+80]
            if not anchors.intersection(m[0].lower() for m in block):continue
            begin,end=lo+block[0].start(),lo+block[-1].end()
            if self.v.score(intent,text[begin:end])[1]:
                return dict(entry=h.entry,kind=kind,span=[h.left,h.right],offset=[begin,end])
    def check(self,w,seg,q,ctx,gate):
        if not granted(gate):return None
        hits=self.core.candidates(w,seg)
        status=self.study.evaluate(w,seg,q,ctx)
        if not granted(gate):return None
        result=dict(work=w,mode=status['status'],available=bool(hits))
        if status['status'] in ('literal','semantic'):
            h=next(h for h in hits if h.entry==status['best'])
            result.update(tier=0 if h.kind=='exact' else 1,entry=h.entry,span=[h.left,h.right],kind=h.kind)
        elif status['status']!='clarify':
            for h in sorted(hits,key=lambda h:(h.priority,h.end-h.start,h.order,h.entry)):
                if not granted(gate):return None
                extra=self.window(w,h,seg,q,ctx)
                if extra:
                    result.update(extra,tier=2)
                    break
        return result if granted(gate) else None
    def menu(self,selected,segments,q,ctx,gate):
        if not granted(gate):return None
        if selected not in self.core.sources or not segments:raise ValueError('Unknown work or no passage')
        cards=[]
        for w in self.core.sources:
            rows=[]
            for seg in segments:
                row=self.check(w,seg,q,ctx,gate)
                if row is None:return None
                rows.append(row)
            counts=Counter(r.get('tier',3) for r in rows)
            cards.append(dict(work=w,lineage=family(w),selected=w==selected,passages=rows,
                              primary=counts[0]+counts[1],exact=counts[0],support=counts[2]))
        cards.sort(key=lambda d:(-d['primary'],-d['exact'],-d['support'],d['work']))
        return dict(selected=selected,cards=cards) if granted(gate) else None
