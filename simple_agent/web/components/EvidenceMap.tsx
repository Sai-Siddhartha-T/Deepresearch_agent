"use client";
import { useState } from "react";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { NotebookReport } from "@/types/research";

export default function EvidenceMap({report, select}: {report: NotebookReport; select: (line:number)=>void}) {
  const [related,setRelated] = useState<number[]>([]);
  const reviews = report.analysis!.reviews;
  const nodes: Node[] = [];
  const edges: Edge[] = [];
  const locations = new Map<string, number[]>();
  const sourceIds = [...new Set(reviews.flatMap(r => [...r.sources, ...r.opposingSources]))];
  function node(id:string, label:string, x:number, y:number, lines:number[]) {
    nodes.push({id,data:{label},position:{x,y},style:{background:"#24212d",color:"#f1edf9",borderColor:"#5a5268",width:190}});
    locations.set(id,lines);
  }
  function edge(source:string,target:string,negative:boolean) {
    edges.push({id:JSON.stringify([source,target]),source,target,label:negative?"contradicts":"supports",
      style:{stroke:negative?"#ef8389":"#7acda0",strokeDasharray:negative?"5 3":undefined}});
  }
  sourceIds.forEach((id,i)=>node("source-"+id,report.sources.find(s=>s.id===id)?.title || id,0,i*120,
    reviews.filter(r=>r.sources.includes(id)||r.opposingSources.includes(id)).map(r=>r.line)));
  reviews.forEach((r,i)=>{
    node(r.claimId,r.claim,500,i*160,[r.line]);
    r.sources.forEach(s=>edge("source-"+s,r.claimId,false));
    if(r.opposingSources.length){
      const conflict="conflict-"+r.claimId;
      node(conflict,"Contradiction · "+r.claimId,250,i*160+50,[r.line]);
      r.opposingSources.forEach(s=>edge("source-"+s,conflict,true));
      edge(conflict,r.claimId,true);
    }
  });
  return <div className="claim-map"><ReactFlow nodes={nodes} edges={edges} fitView
    nodesDraggable={false} nodesConnectable={false} onNodeClick={(_,n)=>{
      const lines = locations.get(n.id)!;
      setRelated(lines.length > 1 ? lines : []);
      select(lines[0]);
    }}>
    <Background/><Controls showInteractive={false}/></ReactFlow>{related.length>1 && <div className="related-claims">Linked claims {reviews.filter(r=>related.includes(r.line)).map(r=><button key={r.claimId} onClick={()=>select(r.line)}>{r.claimId}</button>)}</div>}</div>;
}
