"use client";

import { useState } from "react";
import { AiQuestions } from "@/components/ai";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useAction, useUrlState } from "@/components/ui";
import { api, num, query, useApi, type Data } from "@/lib/api";

const BLANK = { subject: "", grade_level: "", text: "", options: ["", ""], correct: [] as number[], marks: 1 };

export default function Questions() {
  const { t } = useSession();
  const { get, set } = useUrlState();
  const list = useApi(`questions${query({ subject: get("subject"), q: get("q") })}`), subjects = useApi("subjects"), grades = useApi("grade-levels");
  const [form, setForm] = useState<Data>(BLANK);
  const { busy, run, note } = useAction();
  const option = (i: number, text: string) => setForm({ ...form, options: form.options.map((o: string, j: number) => (i === j ? text : o)) });
  const flip = (i: number) => setForm({ ...form, correct: form.correct.includes(i) ? form.correct.filter((c: number) => c !== i) : [...form.correct, i] });
  const drop = (i: number) => setForm({ ...form, options: form.options.filter((_: string, j: number) => j !== i), correct: form.correct.filter((c: number) => c !== i).map((c: number) => (c > i ? c - 1 : c)) });
  return (
    <>
      <Head title="Question bank" />
      <AiQuestions subjects={subjects.data ?? []} grades={grades.data ?? []} onAdded={list.reload} onChange={(q) => { setForm({ ...BLANK, ...q }); document.getElementById("question-form")?.scrollIntoView({ block: "center" }); }} />
      <div className="split">
        <form className="panel" id="question-form" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(form.id ? `questions/${form.id}` : "questions", form.id ? "PATCH" : "POST", { ...form, grade_level: form.grade_level || null }); setForm({ ...BLANK, subject: form.subject, grade_level: form.grade_level }); await list.reload(); return "Saved."; }); }}>
          <h2>{form.id ? "Change question" : "Add question"}</h2>{note}
          <div className="form">
            <Field label="Subject"><Select required value={form.subject} empty="Choose" onChange={(v) => setForm({ ...form, subject: v })} options={subjects.data ?? []} /></Field><Field label="Grade"><Select value={form.grade_level} empty="Any grade" onChange={(v) => setForm({ ...form, grade_level: v })} options={grades.data ?? []} /></Field>
            <Field label="Question"><textarea required value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></Field>
            <div className="field"><span>Answers</span><small>Tick every right answer.</small>{form.options.map((o: string, i: number) => <div key={i} style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}><input type="checkbox" aria-label={`Answer ${i + 1} is right`} checked={form.correct.includes(i)} onChange={() => flip(i)} /><input aria-label={`Answer ${i + 1}`} required value={o} onChange={(e) => option(i, e.target.value)} style={{ flex: 1, minWidth: 0 }} />{form.options.length > 2 && <button type="button" className="plain" onClick={() => drop(i)}>Remove</button>}</div>)}
              <div className="actions">{form.options.length < 8 && <button type="button" className="small-button" onClick={() => setForm({ ...form, options: [...form.options, ""] })}>Add answer</button>}<button type="button" className="small-button" onClick={() => setForm({ ...form, options: ["True", "False"], correct: [] })}>True or false</button></div></div>
            <Field label="Marks"><input type="number" min="0.25" step="0.25" required value={form.marks} onChange={(e) => setForm({ ...form, marks: e.target.value })} /></Field></div>
          <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy || !form.correct.length}>Save</button>{form.id && <button type="button" onClick={() => setForm(BLANK)}>Cancel</button>}</div></form>
        <section className="panel"><h2>Questions</h2>
          <form className="tools" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")) }); }}><span className="actions"><Select aria-label="Subject" value={get("subject")} empty="All subjects" onChange={(v) => set({ subject: v })} options={subjects.data ?? []} /><input name="q" type="search" aria-label="Search questions" placeholder="Search" defaultValue={get("q")} /><button>{t("Search")}</button></span></form>
          {!list.data ? <Loading error={list.error} /> : !list.data.length ? <p>No questions yet.</p> : list.data.map((q: Data) => <div className="question" key={q.id}><b>{q.text}</b><div className="quiet">{q.subject_name}{q.grade_level_name && `, ${q.grade_level_name}`}, {num(q.marks)} marks, used in {q.used} exam{q.used !== 1 && "s"}</div><div>{q.options.map((o: string, i: number) => <span key={i} className={`tag ${q.correct.includes(i) ? "good" : ""}`} style={{ margin: "0.3rem 0.3rem 0 0", whiteSpace: "normal" }}>{o}</span>)}</div>
            <button className="plain" onClick={() => { setForm({ ...q, marks: Number(q.marks), grade_level: q.grade_level ?? "" }); window.scrollTo({ top: 0 }); }}>Change</button><button className="plain" disabled={busy} onClick={() => confirm("Delete this question?") && run(async () => { await api(`questions/${q.id}`, "DELETE"); await list.reload(); return "Deleted."; })}>Delete</button></div>)}</section>
      </div>
    </>
  );
}
