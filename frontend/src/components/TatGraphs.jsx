import React from "react";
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
    {points.map((p,i)=><circle key={i} cx={x(p.t)} cy={y(p.v)} r="4" fill="#1d4ed8"><title>{String(p.lab_number||"")+" | "+readable(p.t)+" | "+p.v+" days"}</title></circle>)}
  </svg>;
}
export default function TatGraphs({data,filters,datasets}) {
  const points=(data?.points||[]).filter(p=>p.tat_days!==null&&p.tat_days!==""&&Number.isFinite(Number(p.tat_days)));
  const groupsMap=new Map();
  points.forEach(p=>{const key=[p.dataset||"",p.item_type||"test",p.test||"Unknown"].join("::");if(!groupsMap.has(key))groupsMap.set(key,{key,dataset:p.dataset||"",type:p.item_type||"test",test:p.test||"Unknown",points:[]});groupsMap.get(key).points.push(p);});
  const groups=[...groupsMap.values()].sort((a,b)=>a.key.localeCompare(b.key));
  const datasetName=key=>datasets.find(d=>d.key===key)?.name||key;
  const printAll=()=>{
    const source=document.getElementById("tat-graph-sections");
    if(!source)return;
    const win=window.open("","_blank");if(!win)return;
    const metadata="From: "+escapeHtml(filters.date_from||"All")+" | To: "+escapeHtml(filters.date_to||"All")+" | Dataset: "+escapeHtml(filters.dataset||"All");
    const html='<!doctype html><html><head><meta charset="utf-8"><title>MDS LIMS TAT graphs</title><style>'+
      '@page{size:A4 landscape;margin:12mm}body{font:12px Arial;color:#172b4d}header{text-align:center;border-bottom:1px solid #aaa}'+
      '.tat-sheet{break-after:page;page-break-after:always}.tat-sheet:last-child{break-after:auto;page-break-after:auto}'+
      '.tat-sheet h3{font-size:16px;margin:12px 0 4px}.tat-sheet svg{width:100%;max-height:160mm}.tat-sheet p{font-size:11px}'+
      'button{margin:16px}@media print{button{display:none}}</style></head><body>'+
      '<header><b>STATE PUBLIC HEALTH &amp; CLINICAL LABORATORY</b><h2>TAT Graphs – Individual Tests and Panels</h2><p>'+metadata+'</p></header>'+
      source.innerHTML+'<button onclick="window.print()">Print / Save as PDF (landscape)</button></body></html>';
    win.document.open();win.document.write(html);win.document.close();
  };
  const exportCsv=()=>{
    const rows=[["Dataset","Type","Test / Panel","Lab number","Completion date","TAT (days)"],...points.map(p=>[p.dataset,p.item_type||"test",p.test,p.lab_number,p.result_date||p.date,p.tat_days])];
    const text="\ufeff"+rows.map(row=>row.map(value=>'"'+String(value??"").replace(/"/g,'""')+'"').join(",")).join("\r\n");
    const url=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="MDS_LIMS_TAT_Individual_Graphs.csv";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  };
  return <div className="space-y-3">
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" disabled={!groups.length} onClick={printAll}><Printer size={16} className="mr-2"/>Print / Save as PDF (landscape)</Button>
      <Button variant="outline" disabled={!points.length} onClick={exportCsv}>Export data (CSV)</Button>
    </div>
    <p className="text-sm text-slate-600">Separate graph for every test or panel. X-axis: actual completion date. Y-axis: TAT (days). A4 landscape, one graph per printed page.</p>
    <div id="tat-graph-sections" className="space-y-4">
      {groups.map(g=>{const a=g.points.map(p=>Number(p.tat_days));const average=a.reduce((x,y)=>x+y,0)/a.length;return <section className="tat-sheet" key={g.key}><Card className="p-4">
        <h3 className="font-semibold">{datasetName(g.dataset)} — {g.test}{g.type==="panel"?" (Panel)":""}</h3>
        <p className="text-xs text-slate-600">Completed: {a.length} · Average: {average.toFixed(2)} days · Minimum: {Math.min(...a)} days · Maximum: {Math.max(...a)} days</p>
        <Plot group={g}/>
      </Card></section>;})}
    </div>
    {!groups.length&&<Card className="p-8 text-center">No completed tests for the selected filters.</Card>}
  </div>;
}
