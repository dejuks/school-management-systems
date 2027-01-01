"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AiWriter } from "@/components/ai";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Select, Tag, useAction, useUrlState } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function Messages() {
  const { has, years, date } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const year = years.find((y) => y.status === "active");
  const list = useApi(`messages?page=${get("page")}`), channels = useApi("messages/channels"), grades = useApi("grade-levels"), sections = useApi(year ? `sections?year=${year.id}` : null);
  const [form, setForm] = useState<Data>({ channel: "sms", audience: "families", grade_level: "", section: "", subject: "", text: "" }), [count, setCount] = useState<Data>(null);
  const { busy, run, note } = useAction();
  useEffect(() => {
    if (!has("admin", "principal", "registrar")) return;
    const timer = setTimeout(() => api("messages", "POST", { ...form, preview: true }).then(setCount).catch(() => setCount(null)), 400);
    return () => clearTimeout(timer);
  }, [form]);
  const change = (x: Data) => setForm({ ...form, ...x });
  const table = <section className="panel"><h2>Sent messages</h2>{!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <p>Nothing sent yet.</p> : <><div className="tools"><span /><button className="small-button" onClick={() => list.reload()}>Refresh</button></div><div className="scroll"><table><thead><tr><th>To</th><th>Message</th><th>Status</th></tr></thead><tbody>{list.data.results.map((m: Data) => <tr key={m.id}><td>{m.name}<div className="quiet">{m.to}</div></td><td>{m.subject && <b>{m.subject}</b>}<div>{m.text.slice(0, 120)}</div></td><td><Tag state={m.status === "sent" ? "done" : m.status === "failed" ? "rejected" : "pending"}>{m.status_label}</Tag><div className="quiet">{date(m.at.slice(0, 10))} {new Date(m.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</div>{m.error && <div className="quiet">{m.error}</div>}</td></tr>)}</tbody></table></div><Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} /></>}</section>;
  return (
    <>
      <Head title="Email and SMS"><Link className="button" href="/messages/rules">What parents are told</Link><Link className="button" href="/messages/phone">Phone for SMS</Link></Head>
      {channels.data && !channels.data[form.channel] && <div className="note warn">{form.channel === "sms" ? <>SMS is not connected yet. <Link href="/messages/phone">Connect the school's phone</Link>.</> : "Email is not connected yet. Fill EMAIL_HOST, EMAIL_USER and EMAIL_PASSWORD in backend/.env and restart."}</div>}
      {!has("admin", "principal", "registrar") ? table : <div className="split"><form className="panel" onSubmit={(e) => { e.preventDefault(); if (confirm(`Send to ${count?.people ?? 0} people?`)) run(async () => { const r = await api("messages", "POST", form); change({ text: "", subject: "" }); await list.reload(); return `Sending to ${r.people} people. Refresh the list to follow it.`; }); }}><h2>New message</h2>{note}
        <AiWriter form={form.channel === "sms" ? "sms" : "notice"} current={form.text} onUse={(text, title) => change({ text, ...(title && form.channel === "email" ? { subject: title } : {}) })} />
        <div className="form"><Field label="Send by"><Select value={form.channel} onChange={(v) => change({ channel: v })} options={[{ id: "sms", name: "SMS" }, { id: "email", name: "Email" }]} /></Field>
          <Field label="To"><Select value={form.audience} onChange={(v) => change({ audience: v })} options={[{ id: "families", name: "All parents" }, { id: "grade", name: "Parents of a grade" }, { id: "section", name: "Parents of a section" }, { id: "staff", name: "All staff" }]} /></Field>
          {form.audience === "grade" && <Field label="Grade"><Select required value={form.grade_level} empty="Choose" onChange={(v) => change({ grade_level: v })} options={grades.data ?? []} /></Field>}{form.audience === "section" && <Field label="Section"><Select required value={form.section} empty="Choose" onChange={(v) => change({ section: v })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>}
          {form.channel === "email" && <Field label="Subject"><input required maxLength={160} value={form.subject} onChange={(e) => change({ subject: e.target.value })} /></Field>}
          <Field label="Message" help={count ? `${count.people} people${form.channel === "sms" && form.text ? `, ${count.parts} SMS each. Amharic letters need more SMS than Latin letters.` : ""}` : undefined}><textarea required value={form.text} onChange={(e) => change({ text: e.target.value })} /></Field></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy || !count?.ready || !count.people}>Send</button></form>{table}</div>}
    </>
  );
}
