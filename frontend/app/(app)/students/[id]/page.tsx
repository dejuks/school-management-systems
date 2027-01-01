"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { Documents } from "@/components/documents";
import { ResultsView } from "@/components/results-view";
import { Journey } from "@/components/journey";
import { ExamPath } from "@/components/school-bits";
import { useSession } from "@/components/session";
import { Field, fromForm, Head, Inputs, Loading, Logins, Select, Tag, toForm, useAction, useUrlState, type FieldSpec } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const RELATIONS = [["father", "Father"], ["mother", "Mother"], ["grandparent", "Grandparent"], ["sibling", "Brother or sister"], ["uncle_aunt", "Uncle or aunt"], ["guardian", "Legal guardian"], ["other", "Other"]].map(([id, name]) => ({ id, name }));
const BASE: FieldSpec[] = [
  { key: "first_name", label: "First name" }, { key: "father_name", label: "Father's name" }, { key: "grandfather_name", label: "Grandfather's name", optional: true },
  { key: "sex", label: "Sex", type: "select", options: [{ id: "F", name: "Female" }, { id: "M", name: "Male" }] }, { key: "birth_date", label: "Birth date", type: "date" },
  { key: "birth_place", label: "Birth place", optional: true }, { key: "nationality", label: "Nationality" }, { key: "national_id", label: "National ID", optional: true },
  { key: "mother_name", label: "Mother's full name", optional: true }, { key: "address", label: "Home address", optional: true }, { key: "previous_school", label: "Previous school", optional: true },
];

function Placement({ enrollment, reload }: { enrollment: Data; reload: () => Promise<void> }) {
  const sections = useApi(`sections${query({ year: enrollment.year, grade_level: enrollment.grade_level })}`);
  const electives = useApi(`curriculum${query({ year: enrollment.year, grade_level: enrollment.grade_level })}`);
  const { busy, run, note } = useAction();
  const [section, setSection] = useState(String(enrollment.section ?? ""));
  const [chosen, setChosen] = useState<number[]>(enrollment.electives);
  const optional = (electives.data ?? []).filter((c: Data) => !c.mandatory && (!c.stream || c.stream === enrollment.stream));
  return (
    <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`enrollments/${enrollment.id}/place`, "POST", { section, electives: chosen }); await reload(); return "Saved."; }); }}>
      <h2>Section for {enrollment.year_name}</h2>
      {note}
      <div className="form">
        <Field label={enrollment.grade_name}><Select required value={section} onChange={setSection} empty="Choose a section" options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: `${s.label}: ${s.students} of ${s.capacity} places used` }))} /></Field>
        {optional.length > 0 && <div className="field wide"><span>Elective subjects</span><div className="actions">{optional.map((c: Data) => <label className="check" key={c.id}><input type="checkbox" checked={chosen.includes(c.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, c.id] : chosen.filter((x) => x !== c.id))} />{c.subject_name}</label>)}</div></div>}
      </div>
      <button style={{ marginTop: "1rem" }} className="main-button" disabled={busy}>Save section</button>
    </form>
  );
}

export default function StudentPage() {
  const { id } = useParams();
  const { has, date } = useSession();
  const { get, set } = useUrlState({ tab: "record" });
  const student = useApi(`students/${id}`);
  const { busy, run, note } = useAction();
  const categories = useApi("student-categories"), houses = useApi("houses");
  const PROFILE: FieldSpec[] = [...BASE, { key: "category", label: "Category", type: "select", optional: true, options: categories.data ?? [] }, { key: "house", label: "House", type: "select", optional: true, options: houses.data ?? [] }];
  const [edit, setEdit] = useState<Data>(null);
  const [guardian, setGuardian] = useState<Data>({ name: "", phone: "", relationship: "mother" });
  const [leaving, setLeaving] = useState<Data>({ kind: "transferred", reason: "", date: today() });
  const [logins, setLogins] = useState<Data[]>([]);
  const s = student.data;
  if (!s) return <Loading error={student.error} />;
  const registry = has("registrar", "principal"), office = has("admin", "principal", "director", "registrar", "auditor");
  const tab = get("tab");
  const tabs = [["record", "Record"], ["results", "Results"], ["way", "All grades"], ["exams", "Grade 6, 8, 12 exams"], ...(office ? [["history", "History"]] : []), ...(registry && s.status === "active" ? [["leave", "Transfer or withdraw"]] : [])];
  const current = s.enrollments.filter((e: Data) => e.status === "active");
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await student.reload(); return text; });
  return (
    <>
      <Head title={s.full_name} back={["/students", "students"]} note={`${s.student_no}${s.current ? `, ${s.current.section ?? s.current.grade}` : ""}`}>
        <Tag state={s.status}>{s.status_label}</Tag>
        {office && s.enrollments.some((e: Data) => e.status === "completed") && <a className="button" href={`/api/transcripts/${id}`} target="_blank">Transcript (PDF)</a>}
      </Head>
      <div className="tabs">{tabs.map(([k, v]) => <button key={k} aria-pressed={tab === k} onClick={() => set({ tab: k })}>{v}</button>)}</div>
      {note}
      <Logins logins={logins} />
      {tab === "results" && <ResultsView student={s.id} />}
      {tab === "way" && <Journey student={s.id} />}
      {tab === "exams" && <ExamPath student={s.id} />}
      {tab === "history" && s.events && (
        <div className="scroll"><table><thead><tr><th>Date</th><th>What happened</th><th>By</th></tr></thead>
          <tbody>{s.events.map((e: Data) => <tr key={e.id}><td>{date(e.at)}</td><td>{e.text}</td><td>{e.by}</td></tr>)}</tbody></table></div>
      )}
      {tab === "leave" && s.status === "active" && (
        <form className="sheet" onSubmit={(e) => { e.preventDefault(); if (confirm(`Close the enrollment of ${s.full_name}?`)) act(async () => { await api(`students/${id}/leave`, "POST", leaving); set({ tab: null }); return "The enrollment is closed. All records are kept."; }); }}>
          <h2>Transfer or withdraw</h2><p>The student leaves the class lists. Marks, attendance and documents stay in the record.</p>
          <div className="form">
            <Field label="Reason for leaving"><Select value={leaving.kind} onChange={(v) => setLeaving({ ...leaving, kind: v })} options={[{ id: "transferred", name: "Transfer to another school" }, { id: "withdrawn", name: "Withdrawal" }]} /></Field>
            <Field label="Last day"><input type="date" required value={leaving.date} onChange={(e) => setLeaving({ ...leaving, date: e.target.value })} /></Field>
            <Field label="Explanation" wide><textarea required value={leaving.reason} onChange={(e) => setLeaving({ ...leaving, reason: e.target.value })} /></Field>
          </div>
          <button className="danger" style={{ marginTop: "1rem" }} disabled={busy}>Close enrollment</button>
        </form>
      )}
      {tab === "record" && (
        <div className="columns">
          {edit ? (
            <form className="sheet" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`students/${id}`, "PATCH", fromForm(PROFILE, edit)); setEdit(null); return "Saved."; }); }}>
              <h2>Change details</h2><div className="form"><Inputs fields={PROFILE} values={edit} onChange={setEdit} /></div>
              <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Save</button><button type="button" onClick={() => setEdit(null)}>Cancel</button></div>
            </form>
          ) : (
            <section className="sheet"><h2>Student</h2>
              <dl className="facts"><dt>Sex</dt><dd>{s.sex === "F" ? "Female" : "Male"}</dd><dt>Birth date</dt><dd>{date(s.birth_date)}</dd><dt>Birth place</dt><dd>{s.birth_place || "Not given"}</dd><dt>Nationality</dt><dd>{s.nationality}</dd>
                <dt>Mother</dt><dd>{s.mother_name || "Not given"}</dd><dt>Address</dt><dd>{s.address || "Not given"}</dd><dt>Previous school</dt><dd>{s.previous_school || "None"}</dd><dt>Category</dt><dd>{s.category_name ?? "None"}</dd><dt>House</dt><dd>{s.house_name ?? "None"}</dd><dt>Username</dt><dd>{s.username ?? "No account"}</dd>{s.registered && <><dt>Registered by</dt><dd>{s.registered.by ?? "Not recorded"}, {date(s.registered.at)}</dd></>}</dl>
              {office && <p style={{ margin: "1rem 0 0" }}><a href={`/api/students/${id}/registration-form`} target="_blank">Print registration form</a></p>}
              {registry && <button style={{ marginTop: "1rem" }} onClick={() => setEdit(toForm(PROFILE, s))}>Change details</button>}
            </section>
          )}
          <section className="sheet"><h2>Parents and guardians</h2>
            <table><tbody>{s.guardians.map((g: Data) => (
              <tr key={g.id}><td><b>{g.name}</b> {g.is_primary && <Tag state="active">Main contact</Tag>}<div className="quiet">{g.relationship_label}, {g.phone}{g.username ? `, username ${g.username}` : ""}</div></td>
                <td>{registry ? <label className="check"><input type="checkbox" checked={g.portal_access} disabled={busy} onChange={(e) => act(async () => { await api(`students/${id}/guardians`, "POST", { link: g.id, portal_access: e.target.checked }); })} />May see records</label> : g.portal_access ? "" : "No access"}
                  {registry && !g.is_primary && <button className="plain" disabled={busy} onClick={() => act(async () => { await api(`students/${id}/guardians`, "POST", { link: g.id, is_primary: true }); })}>Make main contact</button>}</td></tr>
            ))}</tbody></table>
            {registry && (
              <form className="form" style={{ marginTop: "1rem" }} onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`students/${id}/guardians`, "POST", guardian); setGuardian({ name: "", phone: "", relationship: "mother" }); return "Guardian added."; }); }}>
                <Field label="Full name"><input required value={guardian.name} onChange={(e) => setGuardian({ ...guardian, name: e.target.value })} /></Field>
                <Field label="Phone"><input required value={guardian.phone} onChange={(e) => setGuardian({ ...guardian, phone: e.target.value })} /></Field>
                <Field label="Relationship"><Select value={guardian.relationship} onChange={(v) => setGuardian({ ...guardian, relationship: v })} options={RELATIONS} /></Field>
                <div className="actions wide"><button disabled={busy}>Add guardian</button>
                  <button type="button" disabled={busy} onClick={() => act(async () => { const r = await api(`students/${id}/logins`, "POST", {}); setLogins(r.logins); return r.logins.length ? undefined : "Everyone already has an account."; })}>Create missing sign-in accounts</button></div>
              </form>
            )}
          </section>
          <section className="sheet"><h2>Enrollment</h2>
            <table><thead><tr><th>Year</th><th>Class</th><th>Entry</th><th>Status</th></tr></thead>
              <tbody>{s.enrollments.map((e: Data) => <tr key={e.id}><td>{e.year_name}</td><td>{e.section_label ?? e.grade_name}</td><td>{e.entry_label}</td><td>{e.status_label}</td></tr>)}</tbody></table>
          </section>
          {has("registrar", "principal", "director") && current.map((e: Data) => <Placement key={e.id} enrollment={e} reload={student.reload} />)}
          {s.documents && <Documents owner="student" id={s.id} rows={s.documents} reload={student.reload} canEdit={registry} />}
        </div>
      )}
    </>
  );
}
