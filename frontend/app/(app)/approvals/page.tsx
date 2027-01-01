"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const when = (x: string) => new Date(x).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

export default function Approvals() {
  const { get, set } = useUrlState({ state: "mine", page: "1" });
  const { has } = useSession();
  const state = get("state");
  const list = useApi(get("id") ? null : `approvals${query({ state: state === "all" ? "" : state, page: get("page") })}`);
  if (get("id")) return <One id={get("id")} />;
  return (
    <>
      <Head title="Approvals" note={has("officer") ? "Documents that schools of your area sent to your office." : "Documents that wait for a decision, and those already decided."}>{!has("officer") && <Link className="button main-button" href="/papers">Send a document</Link>}</Head>
      <Tabs value={state} onPick={(k) => set({ state: k, page: null })} items={[["mine", "Waiting for me"], ["waiting", "All waiting"], ["approved", "Approved"], ["rejected", "Sent back"], ["all", "All"]]} />
      {!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="panel">{state === "mine" ? "Nothing waits for you." : "Nothing here yet."}</div> : <section className="panel"><div className="scroll"><table><thead><tr><th>Document</th><th>Sent by</th><th>State</th></tr></thead>
        <tbody>{list.data.results.map((a: Data) => <tr key={a.id}><td><Link href={`/approvals?id=${a.id}`}><b>{a.title}</b></Link><div className="quiet">{a.number}{has("officer") && `, ${a.school}`}</div></td><td>{a.sent_by}<div className="quiet">{when(a.sent_at)}</div></td><td><Tag state={a.state === "waiting" ? "pending" : a.state}>{a.state_label}</Tag>{a.waits_for && <div className="quiet">{a.waits_for}</div>}</td></tr>)}</tbody></table></div><Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} /></section>}
    </>
  );
}

function One({ id }: { id: string }) {
  const one = useApi(`approvals/${id}`);
  const { busy, run, note } = useAction();
  const [reason, setReason] = useState("");
  const a = one.data;
  if (!a) return <><Head title="Approval" back={["/approvals", "approvals"]} /><Loading error={one.error} /></>;
  const decide = (approve: boolean) => run(async () => { await api(`approvals/${id}/decide`, "POST", { approve, reason }); await one.reload(); return approve ? "Approved." : "Sent back."; });
  return (
    <>
      <Head title={a.title} back={["/approvals", "approvals"]} note={<>{a.number}, {a.school}. Sent by {a.sent_by}, {when(a.sent_at)}. <Tag state={a.state === "waiting" ? "pending" : a.state}>{a.state_label}</Tag></>}>
        <a className="button main-button" href={`/api/approvals/${id}/file`} target="_blank">Open PDF</a>
        {a.can_withdraw && <button disabled={busy} onClick={() => confirm("Take this document back?") && run(async () => { await api(`approvals/${id}/withdraw`, "POST", {}); await one.reload(); })}>Take back</button>}</Head>
      {note}{a.note && <div className="note">{a.note}</div>}
      <div className="columns">
        <section className="panel"><h2>Steps</h2><ol className="path down">{a.path.map((p: Data) => <li key={p.label} className={p.sign ? (p.sign.approved ? "done" : "no") : p.now ? "now" : ""}><b>{p.label}</b>{p.sign ? <span>{p.sign.approved ? "Approved" : "Sent back"} by {p.sign.name}, {when(p.sign.at)}{p.sign.reason && <em>{p.sign.reason}</em>}</span> : <span>{p.now ? "Waits now" : "Later"}</span>}</li>)}</ol></section>
        {a.can_decide && <section className="panel"><h2>Your decision</h2><p className="quiet">Open the PDF and read it first. Your name and the time are printed on the document.</p>
          <div className="actions"><button className="main-button" disabled={busy} onClick={() => confirm("Approve this document?") && decide(true)}>Approve</button></div>
          <form style={{ marginTop: "1.25rem" }} onSubmit={(e) => { e.preventDefault(); decide(false); }}><Field label="What must be corrected"><textarea required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><button className="danger" style={{ marginTop: "0.75rem" }} disabled={busy}>Send back</button></form></section>}
      </div>
    </>
  );
}
