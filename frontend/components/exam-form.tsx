"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, useApi, type Data } from "@/lib/api";
import { Field, Head, Loading, Select, useAction } from "./ui";

const GRADES = [{ id: 6, name: "Grade 6 exam" }, { id: 8, name: "Grade 8 exam" }, { id: 12, name: "Grade 12 national exam" }];
const STATES = [{ id: "registration", name: "Schools register candidates" }, { id: "results", name: "Schools enter results" }, { id: "closed", name: "Closed: nothing can change" }];
const STREAMS = [{ id: "Natural Science", name: "Natural Science" }, { id: "Social Science", name: "Social Science" }];

export function ExamForm({ exam }: { exam?: Data }) {
  const router = useRouter();
  const options = useApi("network/options"), areas = useApi("areas");
  const { busy, run, note } = useAction();
  const [form, setForm] = useState<Data>(exam ?? null);
  const fresh = (grade: number, year: string | number) => ({ grade, ec_year: year, name: `${GRADES.find((g) => g.id === grade)!.name} ${year} E.C.`, area: "", starts: "", ends: "", pass_percent: 50, state: "registration", subjects: options.data.exam_subjects[grade] });
  useEffect(() => {
    if (!form && options.data) { const now = new Date(); setForm(fresh(6, now.getFullYear() - (now.getMonth() >= 8 ? 7 : 8))); }
  }, [options.data]);
  if (!form || !areas.data) return <Loading error={options.error} />;
  const paper = (i: number, change: Data) => setForm({ ...form, subjects: form.subjects.map((s: Data, j: number) => (i === j ? { ...s, ...change } : s)) });
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api(exam ? `public-exams/${exam.id}` : "public-exams", exam ? "PATCH" : "POST", { ...form, area: form.area || null, starts: form.starts || null, ends: form.ends || null }); router.push("/public-exams"); }); }}>
      <Head title={exam ? `Change ${exam.name}` : "Add public exam"} back={["/public-exams", "public exams"]} />
      <fieldset><legend>The exam</legend><div className="form">
        <Field label="Exam"><Select value={form.grade} disabled={!!exam} onChange={(v) => setForm(fresh(Number(v), form.ec_year))} options={GRADES} /></Field>
        <Field label="School year (E.C.)"><input type="number" required min={2000} max={2100} value={form.ec_year} disabled={!!exam} onChange={(e) => setForm({ ...form, ec_year: e.target.value, name: `${GRADES.find((g) => g.id === Number(form.grade))!.name} ${e.target.value} E.C.` })} /></Field>
        <Field label="Name"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="For schools in" help="Leave it at every school for the national exam."><Select value={form.area ?? ""} empty="Every school" onChange={(v) => setForm({ ...form, area: v })} options={areas.data.map((a: Data) => ({ id: a.id, name: a.full_name }))} /></Field>
        <Field label="First day"><input type="date" value={form.starts ?? ""} onChange={(e) => setForm({ ...form, starts: e.target.value })} /></Field>
        <Field label="Last day"><input type="date" value={form.ends ?? ""} onChange={(e) => setForm({ ...form, ends: e.target.value })} /></Field>
        <Field label="Pass mark (%)" help="Check it with the examination office every year."><input type="number" step="any" min="0" max="100" required value={form.pass_percent} onChange={(e) => setForm({ ...form, pass_percent: e.target.value })} /></Field>
        <Field label="Step now"><Select value={form.state} onChange={(v) => setForm({ ...form, state: v })} options={STATES} /></Field>
      </div></fieldset>
      <fieldset><legend>Subjects</legend>
        <div className="scroll"><table><thead><tr><th>Subject</th><th>Out of</th>{Number(form.grade) === 12 && <th>Only for stream</th>}<th /></tr></thead>
          <tbody>{form.subjects.map((s: Data, i: number) => <tr key={i}><td><input aria-label="Subject" required value={s.name} onChange={(e) => paper(i, { name: e.target.value })} /></td><td><input aria-label="Out of" required type="number" min="1" step="any" style={{ width: "6rem" }} value={s.max} onChange={(e) => paper(i, { max: e.target.value })} /></td>
            {Number(form.grade) === 12 && <td><Select aria-label="Stream" value={s.stream} empty="Everyone" onChange={(v) => paper(i, { stream: v })} options={STREAMS} /></td>}
            <td><button type="button" className="plain" onClick={() => setForm({ ...form, subjects: form.subjects.filter((_: Data, j: number) => j !== i) })}>Remove</button></td></tr>)}</tbody></table></div>
        <button type="button" onClick={() => setForm({ ...form, subjects: [...form.subjects, { name: "", max: 100, stream: "" }] })}>Add subject</button></fieldset>
      {note}
      <button className="main-button" disabled={busy}>Save</button>
    </form>
  );
}
