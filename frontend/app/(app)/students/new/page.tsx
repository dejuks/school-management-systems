"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, fromForm, Head, Inputs, Loading, Logins, Select, toForm, useAction, type FieldSpec } from "@/components/ui";
import { api, ApiError, birr, query, useApi, type Data } from "@/lib/api";

const PERSON: FieldSpec[] = [
  { key: "first_name", label: "First name" }, { key: "father_name", label: "Father's name" }, { key: "grandfather_name", label: "Grandfather's name", optional: true },
  { key: "sex", label: "Sex", type: "select", options: [{ id: "F", name: "Female" }, { id: "M", name: "Male" }] }, { key: "birth_date", label: "Birth date", type: "date", help: "Gregorian calendar" },
  { key: "birth_place", label: "Birth place", optional: true }, { key: "mother_name", label: "Mother's full name", optional: true }, { key: "address", label: "Home address", optional: true }, { key: "national_id", label: "National ID (Fayda)", optional: true },
];
const NO_SECOND = { name: "", phone: "", relationship: "mother" };

export default function RegisterStudent() {
  const { has, date } = useSession();
  const mayAsk = has("registrar", "principal", "teacher");
  const options = useApi(mayAsk ? "registration" : null), categories = useApi("student-categories"), houses = useApi("houses");
  const { busy, run, note } = useAction();
  const [values, setValues] = useState<Data>(null);
  const [second, setSecond] = useState(NO_SECOND);
  const [logins, setLogins] = useState(true);
  const [same, setSame] = useState<Data[]>([]);
  const [done, setDone] = useState<Data>(null);
  const o = options.data;
  const active = o?.years.find((y: Data) => y.status === "active");
  const yearId = values?.year || active?.id || o?.years[0]?.id || "";
  const gradeId = values?.grade_level ?? "";
  const sections = useApi(yearId && gradeId ? `sections${query({ year: yearId, grade_level: gradeId })}` : null);
  if (!mayAsk) return <div className="note warn">Students are registered by the registrar, the principal, and the teachers chosen in <Link href="/registration">Registration period</Link>.</div>;
  if (!o) return <Loading error={options.error} />;
  const mine = o.mine.length > 0 && <section className="panel" style={{ marginTop: "1.25rem" }}><h2>Students you registered</h2><div className="scroll"><table><thead><tr><th>Student</th><th>Class</th><th>Registered</th><th /></tr></thead>
    <tbody>{o.mine.map((m: Data) => <tr key={m.id}><td><b>{m.name}</b><div className="quiet">{m.student_no}</div></td><td>{m.class}</td><td>{date(m.at.slice(0, 10))}</td><td><a href={`/api/students/${m.id}/registration-form`} target="_blank">Print form</a></td></tr>)}</tbody></table></div></section>;
  if (!o.open) return <><Head title="Register student" /><div className="note warn">{o.opens ? `Your registration opens on ${date(o.opens)}.` : "You have no registration duty today. The school administrator chooses the days, the teachers and their grades."}</div>{mine}</>;
  const grade = o.grade_levels.find((g: Data) => String(g.id) === String(gradeId));
  const year = o.years.find((y: Data) => String(y.id) === String(yearId));
  const grades = year?.grades ? o.grade_levels.filter((g: Data) => year.grades.includes(g.id)) : o.grade_levels;
  const place: FieldSpec[] = [
    { key: "year", label: "Academic year", type: "select", options: o.years }, { key: "grade_level", label: "Grade", type: "select", options: grades },
    ...(grade?.uses_streams ? [{ key: "stream", label: "Stream", type: "select", options: o.streams } as FieldSpec] : []),
  ];
  const before: FieldSpec[] = [
    { key: "enrolled_on", label: "First day", type: "date", optional: true, help: "Empty: the first day of the year." },
    { key: "previous_school", label: "Previous school", optional: true }, { key: "previous_average", label: "Last year's average", type: "number", optional: true },
    ...(categories.data?.length ? [{ key: "category", label: "Category", type: "select", optional: true, options: categories.data } as FieldSpec] : []),
    ...(houses.data?.length ? [{ key: "house", label: "House", type: "select", optional: true, options: houses.data } as FieldSpec] : []),
  ];
  const family: FieldSpec[] = [
    { key: "guardian_name", label: "Full name" }, { key: "guardian_relationship", label: "Relationship", type: "select", options: o.relationships },
    { key: "guardian_phone", label: "Phone", help: "For example 0911234567" }, { key: "guardian_email", label: "Email", type: "email", optional: true },
  ];
  const all = [...PERSON, ...place, ...before, ...family];
  const now = { ...toForm(all), section: "", ...values, year: yearId };
  const fitting = (sections.data ?? []).filter((s: Data) => !now.stream || !s.stream || String(s.stream) === String(now.stream));
  // Another grade or stream has other sections.
  const change = (next: Data) => setValues(["year", "grade_level", "stream"].some((k) => String(next[k] ?? "") !== String(now[k] ?? "")) ? { ...next, section: "" } : next);

  const save = (confirmed: boolean) => run(async () => {
    try {
      const body = { ...fromForm(all, now), section: now.section || null, create_logins: logins, second_guardian: second.name.trim() ? second : null, confirm_not_duplicate: confirmed };
      if (!grade?.uses_streams) (body as Data).stream = null;
      setDone(await api("students", "POST", body));
      setSame([]);
      options.reload();
      window.scrollTo(0, 0);
    } catch (e) {
      if (e instanceof ApiError && e.data?.duplicates) setSame(e.data.duplicates);
      throw e;
    }
  });
  const again = (keep: string[]) => { setValues(Object.fromEntries(keep.map((k) => [k, now[k]]))); if (!keep.includes("guardian_name")) setSecond(NO_SECOND); setDone(null); window.scrollTo(0, 0); };

  if (done) return (
    <>
      <Head title={`${done.name} is registered`} note={`Student number ${done.student_no}`} />
      <Logins logins={done.logins} />
      {done.fees.length > 0 && <section className="panel"><h2>Fees to pay</h2><dl className="facts">{done.fees.map((f: Data) => [<dt key={f.name}>{f.name}</dt>, <dd key={`${f.name}a`}>{birr(f.balance)} Birr, before {date(f.due_date)}</dd>])}</dl></section>}
      {!o.always && <Paper student={done.student} />}
      <div className="actions" style={{ marginBottom: "1.25rem" }}>
        <a className="button main-button" href={`/api/students/${done.student}/registration-form`} target="_blank">Print registration form</a>
        {o.always && <Link className="button" href={`/students/${done.student}`}>Open the record, add documents</Link>}
      </div>
      <div className="actions"><button onClick={() => again(["year", "grade_level", "stream", "section"])}>Register another in the same class</button>
        <button onClick={() => again(["year", "father_name", "grandfather_name", "mother_name", "address", "guardian_name", "guardian_relationship", "guardian_phone", "guardian_email"])}>Register a brother or sister</button></div>
    </>
  );
  return (
    <>
      <Head title="Register student" back={["/students", "students"]} note={o.always ? <>The student is in the class as soon as you save. For applicants who must wait for a decision, use <Link href="/admissions">Admissions</Link>.</> : `You register ${grades.map((g: Data) => g.name).join(", ")}${year?.closes ? `, until ${date(year.closes)}` : ""}.`} />
      {!o.years.length && <div className="note warn">There is no open academic year. Add one under School setup first.</div>}
      <form onSubmit={(e) => { e.preventDefault(); save(false); }}>
        <fieldset><legend>Student</legend><div className="form"><Inputs fields={PERSON} values={now} onChange={change} /></div></fieldset>
        <fieldset><legend>Class</legend><div className="form"><Inputs fields={place} values={now} onChange={change} />
          <Field label="Section" help={grade && sections.data && !fitting.length ? "This grade has no section yet. You can place the student later." : undefined}><Select value={now.section} disabled={!grade} onChange={(v) => setValues({ ...now, section: v })} empty="Place later" options={fitting.map((s: Data) => ({ id: s.id, name: `${s.label}: ${s.students} of ${s.capacity} places used` }))} /></Field>
          <Inputs fields={before} values={now} onChange={change} /></div>
          {year && now.enrolled_on && (now.enrolled_on < year.start_date || now.enrolled_on > year.end_date) && <p className="fail">The first day must be inside {year.name}.</p>}</fieldset>
        <fieldset><legend>Parent or guardian</legend><div className="form"><Inputs fields={family} values={now} onChange={change} /></div></fieldset>
        <fieldset><legend>Second guardian (optional)</legend><div className="form">
          <Field label="Full name"><input value={second.name} onChange={(e) => setSecond({ ...second, name: e.target.value })} /></Field>
          <Field label="Relationship"><Select value={second.relationship} onChange={(v) => setSecond({ ...second, relationship: v })} options={o.relationships} /></Field>
          <Field label="Phone"><input required={!!second.name.trim()} value={second.phone} onChange={(e) => setSecond({ ...second, phone: e.target.value })} /></Field></div></fieldset>
        <label className="check" style={{ marginBottom: "1rem" }}><input type="checkbox" checked={logins} onChange={(e) => setLogins(e.target.checked)} />Create sign-in accounts for the student and the guardians</label>
        {note}
        {same.length > 0 && <div className="note warn">{same.map((d) => <p key={d.id}><Link href={`/students/${d.id}`} target="_blank">{d.name}</Link> ({d.number}) is already registered.</p>)}<button type="button" disabled={busy} onClick={() => save(true)}>This is a different person, register</button></div>}
        <button className="main-button" disabled={busy || !o.years.length}>{busy ? "Saving…" : "Register student"}</button>
      </form>
      {mine}
    </>
  );
}

const PAPERS = [["birth_certificate", "Birth certificate"], ["report_card", "Previous report card"], ["transfer_letter", "Transfer letter"], ["photo", "Photo"], ["guardian_id", "Guardian ID"], ["medical", "Medical document"], ["other", "Other"]].map(([id, name]) => ({ id, name }));

/** A registering teacher cannot open the whole record, so papers are added here. */
function Paper({ student }: { student: number }) {
  const { busy, run, note } = useAction();
  const [type, setType] = useState("birth_certificate"), [added, setAdded] = useState<string[]>([]);
  return (
    <form className="panel" style={{ marginBottom: "1.25rem" }} onSubmit={(e) => { e.preventDefault(); const form = e.currentTarget, body = new FormData(form); body.set("student", String(student)); body.set("type", type); run(async () => { const d = await api("documents", "POST", body); setAdded([...added, `${d.type_label}: ${d.name}`]); form.reset(); return "Document added."; }); }}>
      <h2>Add the student's papers</h2>{note}
      <div className="form"><Field label="Document"><Select value={type} onChange={setType} options={PAPERS} /></Field><Field label="File" help="PDF, JPG or PNG, smaller than 5 MB"><input type="file" name="file" required accept=".pdf,.jpg,.jpeg,.png" /></Field></div>
      {added.length > 0 && <ul>{added.map((a) => <li key={a}>{a}</li>)}</ul>}
      <button style={{ marginTop: "1rem" }} disabled={busy}>Add document</button>
    </form>
  );
}
