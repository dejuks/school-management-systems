"use client";

import { Head, Loading, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function Steps() {
  const list = useApi("approval-steps");
  const { busy, run, note } = useAction();
  const d = list.data;
  if (!d) return <Loading error={list.error} />;
  const save = (kind: string, steps: string[] | null) => run(async () => { await api("approval-steps", "PUT", { kind, steps }); await list.reload(); });
  return (
    <>
      <Head title="Approval steps" back={["/approvals", "approvals"]} note={d.government ? "As a government school, your official papers also go to the education office of your woreda, subcity or zone. You can change the steps here." : "Choose who approves each kind of document. The steps follow each other from left to right."} />
      {note}
      {!d.office && <div className="note warn">The school has no place yet, so no education office can approve. Choose the place in School profile.</div>}
      <section className="panel"><div className="scroll"><table><thead><tr><th>Document</th>{d.steps.map((s: Data) => <th key={s.id}>{s.name}</th>)}<th /></tr></thead>
        <tbody>{d.rows.map((r: Data) => <tr key={r.kind}><td><b>{r.name}</b>{!r.steps.length && <div className="quiet">No approval needed</div>}</td>
          {d.steps.map((s: Data) => <td key={s.id}><input type="checkbox" aria-label={`${r.name}: ${s.name}`} checked={r.steps.includes(s.id)} disabled={!d.can_edit || busy || (s.id === "office" && !d.office)} onChange={(e) => save(r.kind, e.target.checked ? [...r.steps, s.id] : r.steps.filter((x: string) => x !== s.id))} /></td>)}
          <td>{r.changed && d.can_edit && <button className="small-button" disabled={busy} onClick={() => save(r.kind, null)}>Use the usual steps</button>}</td></tr>)}</tbody></table></div>
        <p className="quiet" style={{ marginTop: "1rem" }}>Marks have their own steps: the teacher submits, the director reviews, the principal approves and publishes. A person who sends a document does not decide on it; a step that is the sender's own role counts as done by sending.</p></section>
    </>
  );
}
