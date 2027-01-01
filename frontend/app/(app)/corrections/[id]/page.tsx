"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Tag, useAction } from "@/components/ui";
import { api, num, useApi } from "@/lib/api";

export default function Correction() {
  const { id } = useParams();
  const { has, user, date } = useSession();
  const item = useApi(`corrections/${id}`);
  const { busy, run, note } = useAction();
  const [text, setText] = useState("");
  const c = item.data;
  if (!c) return <Loading error={item.error} />;
  const decide = (approve: boolean) => run(async () => { await api(`corrections/${id}/decide`, "POST", { approve, note: text }); await item.reload(); return approve ? "Approved. The total, average and ranks are calculated again." : "Rejected."; });
  return (
    <>
      <Head title={c.student_name} back={["/corrections", "mark corrections"]} note={`${c.sheet_label}, ${c.assessment_name}`}><Tag state={c.status}>{c.status_label}</Tag></Head>
      {note}
      <section className="sheet">
        <dl className="facts"><dt>Present mark</dt><dd>{c.old_status === "scored" ? num(c.old_score) : c.old_status || "Not entered"}</dd><dt>New mark</dt><dd>{c.new_status === "scored" ? `${num(c.new_score)} out of ${num(c.max_mark)}` : c.new_status}</dd><dt>Reason</dt><dd>{c.reason}</dd><dt>Requested by</dt><dd>{c.requested_name}, {date(c.requested_at)}</dd>{c.decided_name && <><dt>Decided by</dt><dd>{c.decided_name}{c.decision_note && `: ${c.decision_note}`}</dd></>}</dl>
      </section>
      {c.status === "pending" && has("principal", "director") && (c.requested_by === user.id ? <div className="note">Another person must decide on your own request.</div> : (
        <section className="sheet"><h2>Decision</h2>
          <Field label="Note" wide help="Required when you reject."><textarea value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy} onClick={() => decide(true)}>Approve correction</button><button className="danger" disabled={busy || !text.trim()} onClick={() => decide(false)}>Reject</button></div>
        </section>
      ))}
    </>
  );
}
