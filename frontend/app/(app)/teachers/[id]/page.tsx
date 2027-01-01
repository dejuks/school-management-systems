"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { clean, PERSON, teaching } from "@/components/teacher-form";
import { Field, fromForm, Head, Inputs, Loading, Logins, Select, Tabs, Tag, toForm, useAction, useUrlState } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export default function TeacherPage() {
  const { id } = useParams();
  const { has, date, school } = useSession();
  const { get, set } = useUrlState({ tab: "record" });
  const tab = get("tab");
  const teacher = useApi(`teachers/${id}`), subjects = useApi("subjects");
  const edit = has("admin", "principal", "director");
  const free = useApi(edit && tab === "classes" ? `teachers/${id}/free` : null);
  const slots = useApi(tab === "timetable" && teacher.data ? `timetable?teacher=${teacher.data.user}` : null);
  const { busy, run, note, setMessage } = useAction();
  const [values, setValues] = useState<Data>(null);
  const [pick, setPick] = useState(""), [username, setUsername] = useState("");
  const [login, setLogin] = useState<Data[]>([]);
  const [status, setStatus] = useState<Data>({ status: "study", reason: "", date: today() });
  const r = teacher.data;
  const fields = [...PERSON, ...teaching(subjects.data)];
  useEffect(() => { if (r && subjects.data) { setValues(toForm(fields, r)); setUsername(`${r.first_name}.${school.code}`.toLowerCase().replace(/[^a-z0-9.]/g, "")); } }, [r, subjects.data]);
  if (!r || !values) return <Loading error={teacher.error || subjects.error} />;
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await teacher.reload(); return text; });
  const periods = [...new Set<number>((slots.data ?? []).map((s: Data) => s.period))].sort((a, b) => a - b);
  const tabs = [["record", "Record"], ["classes", "Classes"], ["timetable", "Timetable"], ["login", "Login"], ...(edit ? [["status", "Status"]] : [])];
  return (
    <>
      <Head title={r.name} back={["/teachers", "teachers"]} note={[r.staff_no, r.education_label, r.field_of_study, r.phone].filter(Boolean).join(", ")}>
        <Tag state={r.status === "active" ? "active" : r.status === "left" ? "withdrawn" : "pending"}>{r.status_label}</Tag>
        {r.staff && has("admin", "principal", "accountant") && <Link className="button" href={`/staff/${r.staff}`}>Salary</Link>}</Head>
      <Tabs items={tabs} value={tab} onPick={(k) => { setMessage(null); setLogin([]); set({ tab: k }); }} />
      {note}<Logins logins={login} />
      {tab === "record" && (edit ? (
        <form onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`teachers/${id}`, "PATCH", clean(fromForm(fields, values))); return "Saved."; }); }}>
          <fieldset><legend>Person</legend><div className="form"><Inputs fields={PERSON} values={values} onChange={setValues} /></div></fieldset>
          <fieldset><legend>Teaching</legend><div className="form"><Inputs fields={teaching(subjects.data)} values={values} onChange={setValues} /></div></fieldset>
          <button className="main-button" disabled={busy}>Save</button></form>
      ) : <section className="panel"><h2>Teaching</h2><dl className="facts"><dt>Can teach</dt><dd>{r.subject_names.join(", ") || "Not recorded"}</dd><dt>In this school since</dt><dd>{date(r.joined_on) || "Not recorded"}</dd></dl></section>)}
      {tab === "classes" && <>
        <div className="totals"><div><b>{r.classes}</b>Classes</div><div><b className={r.periods > r.max_periods ? "fail" : ""}>{r.periods} of {r.max_periods}</b>Periods a week</div><div><b>{r.homerooms.join(", ") || "–"}</b>Homeroom teacher of</div></div>
        {r.periods > r.max_periods && <div className="note warn">This is more than the most periods set for this teacher.</div>}
        {edit && r.status === "active" && <form className="panel" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`assignments/${pick}`, "PATCH", { teacher: r.user }); setPick(""); await free.reload(); return "The class is given to this teacher."; }); }}><h2>Give a class</h2>
          {!free.data ? <Loading error={free.error} /> : !free.data.length ? <p>Every class of this year has a teacher. To change one, take it from that teacher first, or open <Link href="/setup?tab=teachers">Classes and teachers</Link>.</p> : <div className="filters" style={{ margin: 0 }}><Field label="Class without a teacher"><Select required value={pick} onChange={setPick} empty="Choose" options={free.data.map((x: Data) => ({ id: x.id, name: x.trained ? `${x.name} (trained)` : x.name }))} /></Field><button className="main-button" disabled={busy}>Give class</button></div>}</form>}
        {!r.assignments.length ? <div className="panel">No classes this year.</div> : <div className="scroll"><table><thead><tr><th>Section</th><th>Subject</th><th className="num">Periods a week</th>{edit && <th />}</tr></thead>
          <tbody>{r.assignments.map((a: Data) => <tr key={a.id}><td><b>{a.section}</b></td><td>{a.subject} {!a.trained && <Tag state="late">Not in the trained subjects</Tag>}</td><td className="num">{a.periods}</td>{edit && <td className="right"><button className="small-button" disabled={busy} onClick={() => confirm(`Take ${a.subject}, ${a.section} from ${r.name}? The marks stay.`) && act(async () => { await api(`assignments/${a.id}`, "PATCH", { teacher: null }); await free.reload(); return "The class has no teacher now."; })}>Take away</button></td>}</tr>)}</tbody></table></div>}
      </>}
      {tab === "timetable" && (!slots.data ? <Loading error={slots.error} /> : !slots.data.length ? <div className="panel">Nothing in the timetable yet.</div> : <div className="scroll"><table className="week"><thead><tr><th>Period</th>{DAYS.slice(0, slots.data.some((s: Data) => s.day === 6) ? 6 : 5).map((d) => <th key={d}>{d}</th>)}</tr></thead>
        <tbody>{periods.map((p) => <tr key={p}><td><b>{p}</b></td>{DAYS.slice(0, slots.data.some((s: Data) => s.day === 6) ? 6 : 5).map((d, i) => <td key={d}>{slots.data.filter((s: Data) => s.day === i + 1 && s.period === p).map((s: Data) => <div key={s.id}><b>{s.subject_name}</b>{s.section_label}</div>)}</td>)}</tr>)}</tbody></table></div>)}
      {tab === "login" && <section className="panel"><h2>Login account</h2>{r.has_login ? <>
        <dl className="facts" style={{ marginBottom: "1rem" }}><dt>Username</dt><dd>{r.username}</dd><dt>Last sign-in</dt><dd>{r.last_login ? date(r.last_login) : "Never"}</dd></dl>
        {has("admin") ? <Link className="button" href={`/users/${r.user}`}>Open the account</Link> : <p>The system administrator manages passwords and roles under User accounts.</p>}</> : has("admin") && r.status !== "left" ? <form onSubmit={(e) => { e.preventDefault(); act(async () => { setLogin([await api(`teachers/${id}/login`, "POST", { username })]); }); }}>
          <p>This teacher has no login. With one, the teacher can enter marks and attendance.</p><div className="filters" style={{ margin: 0 }}><Field label="Username" help="One for all schools"><input required autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} /></Field><button className="main-button" disabled={busy}>Create login</button></div></form> : <p>This teacher has no login. The system administrator can create one here.</p>}</section>}
      {tab === "status" && edit && <section className="panel"><h2>Status: {r.status_label.toLowerCase()}</h2>
        {r.status === "left" && <p>Left on {date(r.left_on)}. {r.left_reason}</p>}
        {r.status !== "active" && <button className="main-button" disabled={busy} onClick={() => act(async () => { await api(`teachers/${id}/leave`, "POST", { status: "active" }); return "Teaching again."; })}>Back to teaching</button>}
        {r.status !== "left" && <form style={{ marginTop: "1rem" }} onSubmit={(e) => { e.preventDefault(); if (status.status !== "left" || confirm(`${r.name} leaves the school? The login stops. The record and old marks stay.`)) act(async () => { await api(`teachers/${id}/leave`, "POST", status); return "Saved."; }); }}>
          <div className="form"><Field label="Change to"><Select value={status.status} onChange={(v) => setStatus({ ...status, status: v })} options={[...(r.status === "study" ? [] : [{ id: "study", name: "On study leave" }]), { id: "left", name: "Left the school" }]} /></Field>
            {status.status === "left" && <><Field label="Last day"><input type="date" required value={status.date} onChange={(e) => setStatus({ ...status, date: e.target.value })} /></Field><Field label="Reason"><input required maxLength={200} value={status.reason} onChange={(e) => setStatus({ ...status, reason: e.target.value })} /></Field></>}</div>
          <button style={{ marginTop: "1rem" }} disabled={busy}>Save status</button></form>}</section>}
    </>
  );
}
