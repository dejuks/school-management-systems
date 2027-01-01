"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { STAFF } from "@/components/nav";
import { Field, Head, Loading, Select, Tag, useAction, useUrlState } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

export default function Leave() {
  const { has, date } = useSession();
  const { get } = useUrlState({ kind: has(...STAFF) ? "staff" : "student" });
  const kind = get("kind"), staff = kind === "staff";
  const list = useApi(`leave?kind=${kind}`);
  const types = useApi(staff ? "leave-types" : null), children = useApi(!staff && has("parent", "student") ? "portal/children" : null);
  const blank = { type: "", student: "", start: today(), end: today(), reason: "" };
  const [form, setForm] = useState(blank);
  const { busy, run, note } = useAction();
  const decide = (r: Data, approve: boolean) => { const answer = approve ? "" : (prompt("Why is this leave rejected?") ?? ""); if (approve || answer.trim()) run(async () => { await api(`leave/${r.id}/decide`, "POST", { approve, answer }); await list.reload(); return approve ? "Approved." : "Rejected."; }); };
  const asks = staff || !!children.data?.length;
  const table = (
    <section className="panel"><h2>Requests</h2>{!asks && note}{!list.data ? <Loading error={list.error} /> : !list.data.length ? <p>No requests yet.</p> : <div className="scroll"><table><thead><tr><th>Name</th><th>Days</th><th>Reason</th><th>Status</th></tr></thead>
      <tbody>{list.data.map((r: Data) => <tr key={r.id}><td><b>{r.user_name ?? r.student_name}</b><div className="quiet">{r.type_name}</div></td><td>{date(r.start)}{r.end !== r.start && ` to ${date(r.end)}`}<div className="quiet">{r.days} day{r.days > 1 && "s"}</div></td><td>{r.reason}{r.answer && <div className="quiet">Answer: {r.answer}</div>}</td>
        <td>{r.can_decide ? <span className="actions"><button className="small-button" disabled={busy} onClick={() => decide(r, true)}>Approve</button><button className="small-button danger" disabled={busy} onClick={() => decide(r, false)}>Reject</button></span> : <Tag state={r.status}>{r.status_label}</Tag>}</td></tr>)}</tbody></table></div>}</section>
  );
  return (
    <>
      <Head title={staff ? "Staff leave" : "Student leave"} />
      {!asks ? table : <div className="split">
        <form className="panel" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("leave", "POST", { start: form.start, end: form.end, reason: form.reason, ...(staff ? { type: form.type } : { student: form.student || children.data[0].id }) }); setForm(blank); await list.reload(); return "Sent. You get a notification with the answer."; }); }}>
          <h2>Ask for leave</h2>{note}
          <div className="form">
            {staff ? <Field label="Type"><Select required value={form.type} empty="Choose" onChange={(v) => setForm({ ...form, type: v })} options={types.data ?? []} /></Field> : <Field label="Student"><Select value={form.student || children.data?.[0]?.id} onChange={(v) => setForm({ ...form, student: v })} options={(children.data ?? []).map((c: Data) => ({ id: c.id, name: c.full_name }))} /></Field>}
            <Field label="First day"><input type="date" required value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value, end: form.end < e.target.value ? e.target.value : form.end })} /></Field><Field label="Last day"><input type="date" required min={form.start} value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></Field>
            <Field label="Reason"><textarea required maxLength={300} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field></div>
          <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Send request</button></form>{table}</div>}
    </>
  );
}
