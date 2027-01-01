"use client";

import Link from "next/link";
import { useState } from "react";
import { Field, Head, Loading, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

const WORDS: Record<string, string> = { school: "school", student: "student's first name", class: "class", number: "number", status: "absent, late or present", date: "date", fee: "name of the fee", amount: "Birr", exam: "name of the exam", list: "subjects and days", term: "semester", average: "average", rank: "rank", result: "promoted or not", title: "title", note: "text" };

export default function Rules() {
  const list = useApi("message-rules");
  const [edit, setEdit] = useState("");
  const d = list.data;
  if (!d) return <Loading error={list.error} />;
  return (
    <>
      <Head title="What parents are told" back={["/messages", "email and SMS"]} note="Choose for every event whether parents hear about it in the app, by SMS or by email. SMS costs airtime, messages in the app are free." />
      {!d.sms && <div className="note warn">SMS is not connected, so the SMS column has no effect yet. <Link href="/messages/phone">Connect the school's phone</Link>.</div>}
      <div className="rules">{d.rules.map((r: Data) => <Rule key={r.event} rule={r} email={d.email} canEdit={d.can_edit} open={edit === r.event} toggle={() => setEdit(edit === r.event ? "" : r.event)} reload={list.reload} />)}</div>
    </>
  );
}

function Rule({ rule, email, canEdit, open, toggle, reload }: { rule: Data; email: boolean; canEdit: boolean; open: boolean; toggle: () => void; reload: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  const [form, setForm] = useState<Data>({ text: rule.text, days: rule.days });
  const save = (x: Data, text?: string) => run(async () => { await api("message-rules", "PUT", { event: rule.event, ...x }); await reload(); return text; });
  const box = (key: string, label: string, off = false) => <label className="check"><input type="checkbox" checked={rule[key]} disabled={!canEdit || busy || off} onChange={(e) => save({ [key]: e.target.checked })} />{label}</label>;
  return (
    <section className="panel rule">
      <div className="rule-row"><div><h2>{rule.label}</h2><p className="quiet">{rule.when}{rule.days_label && <> Now: <b>{rule.days}</b> {rule.days === 1 ? "day" : "days"}.</>}</p></div>
        <div className="actions">{box("app", "App")}{box("sms", "SMS")}{box("email", "Email", !email && !rule.email)}<button type="button" className="small-button" aria-expanded={open} onClick={toggle}>{open ? "Close" : canEdit ? "Change" : "Show"}</button></div></div>
      {open ? <form className="rule-more" onSubmit={(e) => { e.preventDefault(); save({ text: form.text, ...(rule.days_label ? { days: form.days } : {}) }, "Saved."); }}>
        {note}
        <div className="form">{rule.days_label && <Field label={rule.days_label}><input type="number" min="0" max="60" required disabled={!canEdit} value={form.days} onChange={(e) => setForm({ ...form, days: e.target.value })} /></Field>}
          <Field wide label="Text of the SMS and the email" help={`Write in the language of your parents. These words are filled in: ${rule.words.map((w: string) => `{${w}} ${WORDS[w] ?? ""}`).join(", ")}.`}><textarea maxLength={480} disabled={!canEdit} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></Field></div>
        {rule.everyone_label && <p style={{ marginTop: "0.75rem" }}>{box("everyone", rule.everyone_label)}</p>}
        <p className="quiet" style={{ marginTop: "0.75rem" }}>Example: <b>{rule.sample}</b> ({rule.parts} SMS)</p>
        {canEdit && <button className="main-button" disabled={busy}>Save</button>}
      </form> : note}
    </section>
  );
}
