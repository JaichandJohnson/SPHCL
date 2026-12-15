import React from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Printer } from "@phosphor-icons/react";
const width=960,height=360,left=65,right=24,top=26,bottom=65;
const escapeHtml=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const asTime=s=>{const n=Date.parse(String(s||"").slice(0,10)+"T00:00:00Z");return Number.isFinite(n)?n:null;};
const readable=t=>new Date(t).toISOString().slice(0,10).split("-").reverse().join("-");
function Plot({group}) {
  const points=group.points.map(p=>({...p,t:asTime(p.result_date||p.date),v:Number(p.tat_days)})).filter(p=>p.t!==null&&Number.isFinite(p.v)).sort((a,b)=>a.t-b.t);
  if(!points.length)return <p>No dated results.</p>;
  const first=points[0].t,last=points[points.length-1].t,max=Math.max(1,...points.map(p=>p.v)),pw=width-left-right,ph=height-top-bottom;
  const x=t=>left+(last===first?pw/2:(t-first)/(last-first)*pw);
  const y=v=>top+ph*(1-v/max);
  const ticks=Array.from({length:last===first?1:5},(_,i)=>first+(last-first)*i/4);
  return <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 360" role="img" aria-label="Turnaround time against completion date" className="w-full">
    <rect width="960" height="360" fill="white"/>
    {[0,1,2,3,4].map(n=><g key={n}><line x1={left} x2={width-right} y1={y(max*n/4)} y2={y(max*n/4)} stroke="#cbd5e1" strokeDasharray="4 4"/><text x={left-9} y={y(max*n/4)+4} textAnchor="end" fontSize="12" fill="#243b53">{(max*n/4).toFixed(max<4?1:0)}</text></g>)}
    <line x1={left} x2={left} y1={top} y2={height-bottom} stroke="#243b53"/><line x1={left} x2={width-right} y1={height-bottom} y2={height-bottom} stroke="#243b53"/>
    {ticks.map((t,i)=><text key={i} x={x(t)} y={height-bottom+20} fontSize="11" textAnchor="middle" fill="#243b53">{readable(t)}</text>)}
    <text x={width/2} y={height-12} textAnchor="middle" fontSize="14" fill="#243b53">Result completion date (DD-MM-YYYY)</text>
    <text transform="translate(17 180) rotate(-90)" textAnchor="middle" fontSize="14" fill="#243b53">Turnaround time (days)</text>
    {Number.isFinite(group.threshold) && group.threshold >= 0 && group.threshold <= max &&
      <g><line x1={left} x2={width-right} y1={y(group.threshold)} y2={y(group.threshold)}
          stroke="#d97706" strokeDasharray="7 4" strokeWidth="1.7"/>
        <text x={width-right-4} y={y(group.threshold)-7} textAnchor="end" fontSize="11" fill="#b45309">Limit: {group.threshold} days</text>
      </g>}
    {points.map((p,i)=><circle key={i} cx={x(p.t)} cy={y(p.v)} r={p.suspect?5.5:4}
      fill={p.suspect?"#dc2626":p.exceeded?"#d97706":"#1d4ed8"}>
      <title>{String(p.lab_number||"")+" | "+readable(p.t)+" | "+p.v+" days | "+(p.suspect?"REVIEW DATES":p.exceeded?"EXCEEDED TAT":"Within/No threshold")}</title>
    </circle>)}
  </svg>;
}
export default function TatGraphs({data,filters,datasets,thresholds=[],dateBasis="completion"}) {
  const [reviewFilter,setReviewFilter]=React.useState("all");
  const [focusNormal,setFocusNormal]=React.useState(false);
  // Rendering every chart for every historical test at once can freeze
  // the browser. Render charts in small batches, but keep all data for CSV.
  const [displayCount,setDisplayCount]=React.useState(12);
  React.useEffect(()=>{setDisplayCount(12);},[data]);
  const thresholdMap = new Map((thresholds || []).map(item => [
    [item.dataset, item.item_type || "test", item.test].join("::"),
    Number(item.threshold_days),
  ]));
  const points=(data?.points||[])
    .filter(p=>p.tat_days!==null&&p.tat_days!==""&&Number.isFinite(Number(p.tat_days)))
    .map(p=>{
      const threshold=thresholdMap.get([p.dataset,p.item_type||"test",p.test].join("::"));
      const actual=Number(p.tat_days);
      return {...p, threshold: Number.isFinite(threshold)?threshold:null,
        exceeded:Number.isFinite(threshold)&&actual>threshold,
        suspect:actual<0||actual>365};
    });
  const exceptions=points.filter(p=>p.exceeded||p.suspect)
    .sort((a,b)=>Number(b.suspect)-Number(a.suspect)||Number(b.tat_days)-Number(a.tat_days));
  const visibleExceptions=exceptions.filter(p=>reviewFilter==="all"||
    (reviewFilter==="exceeded"&&p.exceeded)||(reviewFilter==="date"&&p.suspect));
  const groupsMap=new Map();
  points.forEach(p=>{const key=[p.dataset||"",p.item_type||"test",p.test||"Unknown"].join("::");if(!groupsMap.has(key))groupsMap.set(key,{key,dataset:p.dataset||"",type:p.item_type||"test",test:p.test||"Unknown",points:[]});groupsMap.get(key).points.push(p);});
  const groups=[...groupsMap.values()].sort((a,b)=>a.key.localeCompare(b.key));
  const shownGroups=groups.slice(0,displayCount);
  const chartsReadyForPrint=displayCount>=groups.length;
  groups.forEach(g=>{const threshold=thresholdMap.get(g.key);
    g.threshold=Number.isFinite(threshold)?threshold:null;});
  const datasetName=key=>datasets.find(d=>d.key===key)?.name||key;
  const printAll=()=>{
    if(!chartsReadyForPrint){
      setDisplayCount(groups.length);
      return; // All charts are mounted first; next click opens printable full report.
    }
    const source=document.getElementById("tat-graph-sections");
    if(!source)return;
    const win=window.open("","_blank");if(!win)return;
    const metadata="From: "+escapeHtml(filters.date_from||"All")+" | To: "+escapeHtml(filters.date_to||"All")+" | Dataset: "+escapeHtml(filters.dataset||"All");
    const exceptionTable='<section style="break-before:page"><h2>TAT exceptions requiring review</h2><p>Suspicious TAT: negative or over 365 calendar days; not automatically excluded. Threshold alerts use the configured TAT limit for each test/panel.</p><table><thead><tr><th>Lab #</th><th>Dataset</th><th>Test / Panel</th><th>Registered</th><th>Completed</th><th>TAT days</th><th>Limit</th><th>Review</th></tr></thead><tbody>'+
      exceptions.map(p=>'<tr>'+[p.lab_number,p.dataset,p.test,p.date,p.result_date,p.tat_days,p.threshold??"Not configured",p.suspect?"Check dates":p.exceeded?"Exceeded limit":""].map(v=>'<td>'+escapeHtml(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table></section>';
    const html='<!doctype html><html><head><meta charset="utf-8"><title>MDS LIMS TAT graphs</title><style>'+
      '@page{size:A4 landscape;margin:12mm}body{font:12px Arial;color:#172b4d}header{text-align:center;border-bottom:1px solid #aaa}'+
      '.tat-sheet{break-after:page;page-break-after:always}.tat-sheet:last-child{break-after:auto;page-break-after:auto}'+
      '.tat-sheet h3{font-size:16px;margin:12px 0 4px}.tat-sheet svg{width:100%;max-height:160mm}.tat-sheet p{font-size:11px}table{width:100%;border-collapse:collapse;font-size:10px}td,th{border:1px solid #999;padding:5px}th{background:#eef2f7}tr{break-inside:avoid}'+
      'button{margin:16px}@media print{button{display:none}}</style></head><body>'+
      '<header><b>STATE PUBLIC HEALTH &amp; CLINICAL LABORATORY</b><h2>TAT Graphs – Individual Tests and Panels</h2><p>'+metadata+'</p></header>'+
      source.innerHTML+exceptionTable+'<button onclick="window.print()">Print / Save as PDF (landscape)</button></body></html>';
    win.document.open();win.document.write(html);win.document.close();
  };
  const exportCsv=()=>{
    const rows=[["Dataset","Type","Test / Panel","Lab number","Registered","Completed","TAT (days)","Threshold (days)","Exceeded","Review dates"],...points.map(p=>[p.dataset,p.item_type||"test",p.test,p.lab_number,p.date,p.result_date,p.tat_days,p.threshold??"",p.exceeded?"Yes":"No",p.suspect?"Yes":"No"])];
    const text="\ufeff"+rows.map(row=>row.map(value=>'"'+String(value??"").replace(/"/g,'""')+'"').join(",")).join("\r\n");
    const url=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="MDS_LIMS_TAT_Individual_Graphs.csv";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  };
  return <div className="space-y-3">
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" disabled={!groups.length} onClick={printAll}><Printer size={16} className="mr-2"/>{chartsReadyForPrint?"Print / Save as PDF (landscape)":"Prepare all graphs for PDF"}</Button>
      <Button variant="outline" disabled={!points.length} onClick={exportCsv}>Export data (CSV)</Button>
    </div>
    <p className="text-sm text-slate-600">Separate graph for every test or panel. X-axis: actual completion date. Y-axis: TAT (days). Date filter: {dateBasis==="registration"?"registration date":"completion date"}. Showing {Math.min(displayCount,groups.length)} of {groups.length} graphs to keep the page responsive. For the full landscape PDF, select Prepare all graphs for PDF, then Print / Save as PDF.</p>
    <Card className="space-y-3 p-4">
      <h3 className="font-semibold">TAT exceptions and unusual dates</h3>
      <p className="text-sm text-slate-600">{points.filter(p=>p.exceeded).length} results exceed a configured limit; {points.filter(p=>p.suspect).length} results have an unusual TAT (negative or over 365 days). These require review, not automatic deletion or correction. Click Open record to inspect the saved dates.</p>
      <div className="flex flex-wrap items-center gap-3">
        <select value={reviewFilter} onChange={event=>setReviewFilter(event.target.value)}
          className="rounded border p-2 text-sm">
          <option value="all">All exceptions ({exceptions.length})</option>
          <option value="exceeded">Exceeded configured TAT ({points.filter(p=>p.exceeded).length})</option>
          <option value="date">Review unusual dates ({points.filter(p=>p.suspect).length})</option>
        </select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={focusNormal} onChange={event=>setFocusNormal(event.target.checked)}/>
          Focus graph on TAT ≤ 365 days (outliers still listed)
        </label>
      </div>
      <div className="max-h-[420px] overflow-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-slate-100"><tr className="text-left">
            <th className="p-2">Lab #</th><th className="p-2">Test / panel</th>
            <th className="p-2">Registered</th><th className="p-2">Completed</th>
            <th className="p-2">TAT (days)</th><th className="p-2">Limit</th>
            <th className="p-2">Flag</th><th className="p-2">Record</th>
          </tr></thead>
          <tbody>{visibleExceptions.map((p,i)=><tr key={[p.record_id,p.test,p.result_date,i].join(":")} className="border-t">
            <td className="p-2">{p.lab_number||"—"}</td>
            <td className="p-2">{p.dataset} · {p.test}</td>
            <td className="p-2">{p.date||"—"}</td>
            <td className="p-2">{p.result_date||"—"}</td>
            <td className="p-2 font-semibold">{p.tat_days}</td>
            <td className="p-2">{p.threshold??"Not configured"}</td>
            <td className="p-2">{p.suspect?<span className="text-red-700">Review dates{p.exceeded?"; exceeds limit":""}</span>:
              <span className="text-amber-700">Exceeds limit</span>}</td>
            <td className="p-2">{p.record_id?<Link className="text-blue-700 underline" to={`/entry/${encodeURIComponent(p.record_id)}`}>Open record</Link>:"—"}</td>
          </tr>)}</tbody>
        </table>
        {!visibleExceptions.length&&<p className="p-4 text-slate-500">No exceptions match this filter.</p>}
      </div>
    </Card>
    <p className="text-xs text-slate-600">Blue = other completed results; amber = configured threshold exceeded; red = TAT over 365 days or negative. The threshold is per test/panel and configured under Master Data.</p>
    <div id="tat-graph-sections" className="space-y-4">
      {shownGroups.map(g=>{const a=g.points.map(p=>Number(p.tat_days));const average=a.reduce((x,y)=>x+y,0)/a.length;return <section className="tat-sheet" key={g.key}><Card className="p-4">
        <h3 className="font-semibold">{datasetName(g.dataset)} — {g.test}{g.type==="panel"?" (Panel)":""}</h3>
        <p className="text-xs text-slate-600">Completed: {a.length} · Average: {average.toFixed(2)} days · Minimum: {Math.min(...a)} days · Maximum: {Math.max(...a)} days</p>
        <Plot group={focusNormal ? {...g,points:g.points.filter(p=>!p.suspect)} : g}/>
      </Card></section>;})}
    </div>
    {groups.length>displayCount && <div className="flex flex-wrap gap-2">
      <Button variant="outline" onClick={()=>setDisplayCount(n=>Math.min(n+12,groups.length))}>
        Show 12 more graphs ({groups.length-displayCount} remaining)
      </Button>
      <Button variant="outline" onClick={()=>setDisplayCount(groups.length)}>
        Show all graphs
      </Button>
    </div>}
    {!groups.length&&<Card className="p-8 text-center">No completed tests for the selected filters.</Card>}
  </div>;
}
