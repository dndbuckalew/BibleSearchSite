"""Read only presentation metadata at request time."""
import hashlib,json,contextlib,re
from backend.study_vocab import Vocabulary,screening,ungrounded
from backend.studies import safe

class Decide:
    def __init__(self,catalog):
        self.catalog=catalog
        self.pin=catalog.stamp
        from pathlib import Path
        if hashlib.sha256(catalog.path.with_name('Vocabulary.psv').read_bytes()).hexdigest()!='114364fba5c60da673f5600c64a5cc2a5232c29ddbc3c52c13784080cf045c08':
            raise ValueError('Vocabulary')
        self.v=Vocabulary()
        with contextlib.closing(catalog.connect()) as db:
            self.books={name.casefold():code for name,code in db.execute('select distinct book_name,book_code from scripture_presentation')}
            self.books.update({code.lower():code for code in list(self.books.values())})
            self.books['psalm']='PSA'

    def direct(self,q,ref):
        match=re.fullmatch(r'(.+?)\s+(\d+)(?::(\d+)(?:\s*[-–]\s*(?:(\d+):)?(\d+))?)?',q.strip())
        if not match:return False
        name,c,a,d,z=match.groups()
        return (self.books.get(name.casefold())==ref[0] and
            (int(c),int(a or 1))<=ref[1:]<=(int(d or c),int(z or a or 999)))

    def __call__(self,q,ctx,ref,w,pin):
        if self.catalog.version()!=self.pin or not safe(q) or not ctx.strip():raise ValueError('scope')
        if not self.direct(q,ref):return 3,None
        rows=self.catalog.query(ref,w)
        if not rows:return 3,None
        x=rows[0]
        proof=dict(work=w,reference=' '.join(map(str,ref)),entry=x['source_entry'],
            edition=x['source_revision'],digest=x['source_digest'],span=x['source_reference'])
        return 2,proof

from backend.study_vocab import tokens, FUNCTION_WORDS
import gzip
class Expanded(Decide):
    def __init__(self,catalog):
        super().__init__(catalog)
        source=catalog.path.with_name('Windows.json.gz')
        data=source.read_bytes()
        if hashlib.sha256(data).hexdigest()!='bf50fad98e2760f442f82f1182a5c76759d2152c95ce656786dfe67ef0231572':raise ValueError('metadata')
        self.evidence=json.loads(gzip.decompress(data))
        self.forms={word:set(pair.split()) for pair in 'help helps|member members|enemy enemies|heart hearts|call calls|trouble troubles|sinner sinners|child children|father fathers|word words|give gives|people peoples|shepherd shepherds|burden burdens|prayer prayers|commandment commandments|disciple disciples|fruit fruits|spirit spirits|renew renewed|approach approaches|change changes|cup cups|show shows|ask asking|seek seeking|water waters|parent parents|runner runners'.split('|') for word in pair.split()}

    def __call__(self,q,ctx,ref,w,pin):
        if self.catalog.version()!=self.pin or not safe(q) or not ctx.strip():raise ValueError('scope')
        if self.direct(q,ref):return super().__call__(q,ctx,ref,w,pin)
        ask,context,ambiguous=self.v.intent(q,ctx)
        if not ask or ambiguous or screening(q) or ungrounded(self.v,q,ctx):return 3,None
        rows=self.catalog.query(ref,w)
        anchors=set(tokens(ctx))-set(tokens(q))-FUNCTION_WORDS-set('that this with there from through which when their have them those'.split())
        anchors={t for t in anchors if len(t)>3 and (t,) not in self.v.alias}
        def hashed(values):return {hashlib.sha256(x.encode()).hexdigest()[:24] for x in values}
        exact=hashed(anchors)
        related=hashed({t for anchor in anchors for t in self.forms.get(anchor,()) if (t,) not in self.v.alias and t not in tokens(q)}) if w in ('MHC','JFB','TDavid') else set()
        choices=[]
        # An exact primary note has priority over broader ranges.
        primary_width=min((x['verse_end']-x['verse_start'] for x in rows
            if x['relationship_type']=='PRIMARY'),default=999999)
        for i,x in enumerate(rows):
            info=self.evidence.get(x['source_entry'],{})
            tags=set(info.get('tags',()))
            width=x['verse_end']-x['verse_start']
            if x['relationship_type']=='PRIMARY' and (not width or primary_width>0) and width<10 and set(ask)<=tags:
                choices.append((int(width>0),width,-len(set(context)&tags),i))
            for verse,topics,words in info.get('windows',()):
                if verse and verse!=ref[-1]:continue
                if not set(ask)<=set(topics):continue
                if not (exact|related).intersection(words):continue
                if w=='JFB' and width and len(exact.intersection(words))<2:continue
                choices.append((2,width,-len(set(context)&set(topics)),i))
                break
        if not choices:return 3,None
        tier,_,_,i=min(choices)
        x=rows[i]
        return tier,dict(work=w,reference=' '.join(map(str,ref)),entry=x['source_entry'],
            edition=x['source_revision'],digest=x['source_digest'],span=x['source_reference'])
