"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, StudentSearch, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const ABOUT: Record<string, string> = {
  class_list: "Every student with number, age, birth date, guardian and phone.", mark_roster: "The yearly roster: every semester and the year, with total, average, rank, absence, conduct and decision.", exam_result: "All subjects of one semester, with total, average and rank.",
  exam_schedule: "Days, hours, rooms and invigilators.", exam_sheet: "One page for each exam. Students sign, and the invigilator counts the papers.", mark_sheet: "Empty columns for writing marks by hand, one page for each subject.", timetable: "The lessons of the week.",
  teacher_timetable: "All lessons of one teacher.", report_cards: "One page for each student, after the results are published.", transcript: "All years of one student.", certificate: "A certificate that is already issued.",
};

export default function Papers() {
  const { has, user, years } = useSession();
  const { get, set } = useUrlState({ kind: "class_list" });
  const list = useApi("papers");
  const office = has("admin", "principal", "director", "registrar", "auditor");
  const year = years.find((y) => String(y.id) === get("year")) ?? years.find((y) => y.status === "active") ?? years[0];
  const sections = useApi(year ? `sections?year=${year.id}${office ? "" : "&mine=1"}` : null), teachers = useApi(office ? "teachers" : null);
  const certificates = useApi(office && get("kind") === "certificate" ? "certificates" : null);
  const [student, setStudent] = useState<Data>(null), [text, setText] = useState("");
  const { busy, run, note } = useAction();
  const kind = list.data?.find((k: Data) => k.id === get("kind")) ?? list.data?.[0];
  if (!list.data) return <Loading error={list.error} />;
  if (!kind) return <div className="note warn">There are no documents for your role.</div>;
  const needs = (x: string) => kind.needs.includes(x);
  const grades = [...new Map((sections.data ?? []).map((s: Data) => [s.grade_level, s.grade_name])).entries()] as [number, string][];
  const term = get("term") || year?.terms.find((t: Data) => t.status === "open")?.id || year?.terms[0]?.id;
  const where = get("class") || (sections.data?.[0] ? `s${sections.data[0].id}` : "");
  const choice: Data = {
    ...(needs("class") && where ? (where[0] === "g" ? { grade: where.slice(1), year: year?.id } : { section: where.slice(1) }) : {}), ...(needs("term") ? { term } : {}),
    ...(needs("teacher") ? { teacher: get("teacher") || (office ? teachers.data?.[0]?.user : user.id), year: year?.id } : {}), ...(needs("student") ? { student: student?.id } : {}), ...(needs("certificate") ? { certificate: get("certificate") } : {}),
  };
  const ready = Object.values(choice).every(Boolean) && Object.keys(choice).length > 0;
  return (
    <>
      <Head title="Print documents" note="Every document opens as a PDF with the school's name and logo." />
      <div className="split wide-right">
        <nav className="panel pick" aria-label="Documents">{list.data.map((k: Data) => <button key={k.id} type="button" aria-pressed={k.id === kind.id} onClick={() => set({ kind: k.id })}>{k.name}</button>)}</nav>
        <section className="panel"><h2>{kind.name}</h2><p className="quiet">{ABOUT[kind.id]}</p>
          <div className="form">
            {(needs("class") || needs("teacher")) && <Field label="Academic year"><Select value={year?.id} onChange={(v) => set({ year: v, class: null, term: null })} options={years} /></Field>}
            {needs("class") && <Field label="Class"><Select value={where} onChange={(v) => set({ class: v })} options={[...(sections.data ?? []).map((s: Data) => ({ id: `s${s.id}`, name: s.label })), ...(office ? grades.map(([id, name]) => ({ id: `g${id}`, name: `${name}, all sections` })) : [])]} /></Field>}
            {needs("term") && <Field label="Semester"><Select value={term} onChange={(v) => set({ term: v })} options={year?.terms ?? []} /></Field>}
            {needs("teacher") && office && <Field label="Teacher"><Select value={choice.teacher} onChange={(v) => set({ teacher: v })} options={(teachers.data ?? []).map((t: Data) => ({ id: t.user, name: t.name }))} /></Field>}
            {needs("certificate") && <Field label="Certificate"><Select value={get("certificate")} empty="Choose" onChange={(v) => set({ certificate: v })} options={(certificates.data?.results ?? certificates.data ?? []).map((c: Data) => ({ id: c.id, name: `${c.number}, ${c.student_name}` }))} /></Field>}
          </div>
          {needs("student") && (student ? <p><b>{student.name}</b> {student.student_no} <button type="button" className="plain" onClick={() => setStudent(null)}>Choose another</button></p> : <StudentSearch onPick={setStudent} />)}
          {needs("class") && sections.data && !sections.data.length && <div className="note warn">There is no class for you in this year.</div>}
          <div className="actions" style={{ marginTop: "1.25rem" }}>{ready ? <a className="button main-button" href={`/api/papers/${kind.id}${query(choice)}`} target="_blank">Open PDF</a> : <button className="main-button" disabled>Open PDF</button>}</div>
          <div className="approve-box"><h3>Approval</h3>
            {!kind.steps.length ? <p className="quiet">This document needs no approval in your school.{has("admin", "principal") && <> <Link href="/approvals/steps">Change the steps</Link></>}</p> : <><ol className="path">{kind.steps.map((s: string) => <li key={s}>{s}</li>)}</ol>
              <p className="quiet">The document is kept as it is now. After the last step it shows who approved it and when.</p>{note}
              <Field label="Note for the approver (optional)"><input maxLength={300} value={text} onChange={(e) => setText(e.target.value)} /></Field>
              <div className="actions" style={{ marginTop: "0.75rem" }}><button type="button" disabled={busy || !ready} onClick={() => run(async () => { const r = await api("approvals", "POST", { kind: kind.id, note: text, ...choice }); setText(""); return r.state === "approved" ? `${r.number} is approved.` : `${r.number} is sent. It waits for: ${r.waits_for}.`; })}>Send for approval</button><Link href="/approvals">See sent documents</Link></div></>}</div>
        </section>
      </div>
    </>
  );
}
