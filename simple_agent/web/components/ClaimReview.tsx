import type { NotebookReport } from "@/types/research";

export function ClaimReviewDrawer({report, select}:{report:NotebookReport;select:(line:number)=>void}) {
  const analysis = report.analysis!;
  return <details className="trace claim-drawer"><summary>Claim Review · {analysis.reviews.length}</summary>
    <small>{analysis.provider}</small>
    {analysis.reviews.map(r=><section key={r.claimId}><button onClick={()=>select(r.line)}>
      <b data-status={r.status}>{r.status}</b> {r.claim}</button><p>{r.criticNote}</p>
      {r.opposingSources.length>0 && <small>Opposing sources · {r.opposingSources.join(", ")}</small>}
    </section>)}</details>;
}

export function KnowledgeDelta({report, select}:{report:NotebookReport;select:(line:number)=>void}) {
  const analysis=report.analysis!;
  if(!analysis.delta) return null;
  return <section className="claim-drawer"><h2>Knowledge Delta</h2>
    {!analysis.delta.length && <p>No comparable file and web findings found.</p>}
    {analysis.delta.map((d,i)=><section key={i}><b>{d.kind}</b>
      {([[d.fileClaim,d.fileSource,"File"],[d.webClaim,d.webSource,"Web"]] as const).map(([id,source,origin])=>{
        const r=analysis.reviews.find(v=>v.claimId===id);
        return r && <p key={origin}><button onClick={()=>select(r.line)}>{origin} · {report.sources.find(s=>s.id===source)?.title || source} — {r.claim}</button></p>;
      })}</section>)}</section>;
}
