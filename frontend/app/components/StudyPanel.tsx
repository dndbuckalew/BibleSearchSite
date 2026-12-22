"use client";
import { useEffect, useRef, useState, type RefObject } from "react";
import { saveResultsPdf, type DownloadPreference } from "../lib/resultsPdf";
import { studyEvents } from "../lib/btaApi";

const groups = [
  { title: "Historical scholars", names: ["MHC","JFB","Wesley","Clarke","Barnes","TDavid"] },

];
const labels: Record<string,string> = {
  MHC:"Matthew Henry", JFB:"Jamieson, Fausset and Brown", Wesley:"John Wesley",
  Clarke:"Adam Clarke", Barnes:"Albert Barnes", TDavid:"Charles Spurgeon",

};
type Item = { index:number; status:string; source?:string;text?:string;url?:string;version?:string;canSave?:boolean;credit?:string };
export default function StudyPanel({render,token,refs,explore,preference,saveReason,onPanel,panelId,trigger,onLabel}:{panelId:string;trigger:RefObject<HTMLButtonElement|null>;onLabel:(label:string)=>void;preference?:DownloadPreference;saveReason?:string;onPanel:(id:string)=>void;render:string;token:string;refs:string[];explore:(i:number)=>void}) {
  const [open,setOpen]=useState(false);
  const [cards,setCards]=useState<string[]>([]);
  const [work,setWork]=useState("");
  const [rows,setRows]=useState<Item[]>([]);
  const [complete,setComplete]=useState(false);
  const [saving,setSaving]=useState(false);
  const [note,setNote]=useState("");
  const active=useRef<AbortController|null>(null);
  const [accessNotice,setAccessNotice]=useState("");
  useEffect(()=>{
    onLabel(open && work ? labels[work] : "");
    return ()=>onLabel("");
  },[work,open,onLabel]);
  useEffect(()=>()=>active.current?.abort(),[]);
  useEffect(()=>{
    onPanel(open ? render : "");
    return ()=>onPanel("");
  },[open,render,onPanel]);
  const readings=rows.filter(r=>r.text);
  const allowed=complete && readings.length>0 && readings.every(r=>r.canSave && r.url && r.version && r.source);
  async function save() {
    const request=active.current;
    if(!allowed || saving || saveReason || !preference || !request)return;
    setSaving(true);
    try {
      const outcome=await saveResultsPdf(labels[work],readings.map((r,i)=>({
        heading:refs[r.index],
        text:r.text+"\n\n["+(i+1)+"] "+r.source+" · CrossWire "+r.version+" · "+r.url+" "+(r.credit||"")
      })), preference, {authorize:async()=>{
        let count=0;
        for await(const ev of studyEvents(render,work,token,request.signal)){
          if(request.signal.aborted || active.current!==request)throw Error();
          if(ev.status==="complete" && count===rows.length)return;
          const r=rows[count++];
          if(!r || ev.status!==r.status || ev.index!==r.index || ev.text!==r.text ||
             ev.credit!==r.credit || ev.url!==r.url || ev.version!==r.version || ev.source!==r.source || (r.text && !ev.canSave))throw Error();
        }
        throw Error();
      }});
      if(!request.signal.aborted)setNote(outcome==="cancelled"?"Save cancelled.":"Commentary PDF saved.");
    } catch {
      if(!request.signal.aborted)setNote("Unable to save. Reopen commentary to refresh access.");
    } finally {setSaving(false);}
  }
  function hide(restoreFocus=true) {
    active.current?.abort();setOpen(false);setRows([]);setCards([]);setWork("");
    if(restoreFocus)trigger.current?.focus();
  }
  useEffect(() => {
    if (!open) return;
    const watch = new AbortController();
    let checking=false;
    const check = async () => {
      if(checking || watch.signal.aborted)return;
      checking=true;
      try {
        for await (const event of studyEvents(render,undefined,token,watch.signal)) {
          if(watch.signal.aborted)return;
          if(event.status==="cards" && event.works && (!work || event.works.includes(work))) {
            if(!work)setCards(event.works);
            return;
          }
          break;
        }
      } catch { /* Clear stale metadata if authorization is lost. */ }
      finally {checking=false;}
      if(!watch.signal.aborted){
        hide(false);
        setAccessNotice("Commentary access could not be confirmed. Reopen commentary or run your question again to refresh this reading.");
      }
    };
    const timer=window.setInterval(check,15000);
    window.addEventListener("focus",check);
    return ()=>{watch.abort();window.clearInterval(timer);window.removeEventListener("focus",check)};
  },[open,render,token,work]);
  async function load(choice?:string) {
    active.current?.abort();
    const pending=new AbortController();active.current=pending;
    setAccessNotice("");setComplete(false);setOpen(true);setWork(choice||"");setRows([]);setCards([]);setNote("Checking sources…");
    try {
      for await(const event of studyEvents(render,choice,token,pending.signal)) {
        if(pending.signal.aborted)return;
        if(event.status==="cards" && event.works) {
          setCards(event.works);setNote(event.works.length?"Choose a source.":"No sources available.");return;
        }
        if(event.status==="complete"){setComplete(true);setNote("");return;}
        if(!["primary","support","passage","missing"].includes(event.status)||event.index===undefined||!refs[event.index])throw Error();
        const item={...event,index:event.index};
        setRows(prev=>[...prev,item]);
      }
      throw Error();
    } catch {
      if(!pending.signal.aborted){setRows([]);setCards([]);setNote("Commentary is unavailable. Your Scripture is still here.");}
    }
  }
  return <div id={panelId} className="space-y-3 border-t pt-3">
    <button type="button" ref={trigger} className="bta-button scroll-mt-32" aria-expanded={open}
      onClick={()=>open?hide():void load()}>{open?"Hide commentary":"Explore commentary"}</button>
    {accessNotice && <p role="status" className="text-sm">{accessNotice}</p>}
    {open && <div className="space-y-2">
      <h4 className="font-semibold">{work?labels[work]:"Scholar selection"}</h4>
      {work && <div className="sticky top-0 z-10 bg-white py-2 flex flex-wrap gap-2">
        <button type="button" className="bta-button" onClick={()=>void load()}>Change scholar</button>
        {readings.length>0 && <button type="button" className="bta-button" onClick={()=>void save()}
          disabled={!allowed || !!saveReason || !preference || saving}>{saving?"Saving PDF…":"Save commentary"}</button>}
        <button type="button" className="underline" onClick={()=>hide()}>Return to Scripture results</button>
      </div>}
      {complete && readings.length>0 && <p className="text-sm">{!allowed?"Saving is unavailable for this selection.":saveReason}</p>}
      <p role="status"  className="text-sm">{note}</p>
      {groups.map(group=>{
        const names=group.names.filter(n=>cards.includes(n));
        return names.length?<details key={group.title}><summary className="cursor-pointer">{group.title}</summary>
          {names.map(n=><button type="button" key={n} className="block py-2 text-left underline"
            onClick={()=>void load(n)}>{labels[n]}</button>)}</details>:null;
      })}
      <div aria-live="polite" className="space-y-4">
        {rows.map(row=><article key={row.index} className="space-y-2">
          <button type="button" className="font-semibold underline"
            onClick={()=>{hide();explore(row.index);}}>{refs[row.index]}</button>
          {row.status==="missing" ? <p>No matching material. Try another scholar.</p> :
            <>
              {row.status==="support" && <p className="text-sm">Supporting passage</p>}
              {row.text ? <p className="whitespace-pre-wrap" dir="auto">{row.text} <sup>[{readings.indexOf(row)+1}]</sup></p>
                : <p>Reference only. Commentary text is unavailable for this passage.</p>}
              <p className="text-sm">{row.url ? <a className="underline" href={row.url} target="_blank" rel="noopener noreferrer">
                [{readings.indexOf(row)+1}] {row.source} · CrossWire {row.version} {row.credit}</a> : row.source}</p>
            </>}
        </article>)}
      </div>
      <button type="button" className="block underline" onClick={()=>hide()}>Return to Scripture results</button>
    </div>}
  </div>;
}
