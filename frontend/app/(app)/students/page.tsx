"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Select, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

export default function Students() {
  const { has } = useSession();
  return has("teacher") && !has("admin", "principal", "director", "registrar", "auditor") ? <TeacherStudents /> : <AllStudents />;
}

/** A teacher sees only assigned classes, and during registration the grades of the duty. Nothing is listed before a class or a grade is chosen. */
function TeacherStudents() {
  const { t } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const options = useApi("students/my-filters"), o = options.data;
  const registering = get("show") === "registering" && !!o?.registering;
  const from = registering ? o.registering : o?.classes;
  const grade = get("grade"), section = get("section"), chosen = !!(grade || section);
  const list = useApi(o && chosen ? `students${query({ q: get("q"), grade_level: grade, section, registering: registering ? "1" : "", page: get("page") })}` : null);
  if (!o) return <Loading error={options.error} />;
  const sections = from.sections.filter((s: Data) => !grade || String(s.grade) === grade);
  return (
    <>
      <Head title={t("Students")} note={chosen && list.data ? `${list.data.count} ${list.data.count === 1 ? "student" : "students"}` : registering ? "Students of the grades you register." : "Students of the classes you teach."}>{o.registering && <Link className="button main-button" href="/students/new">Register student</Link>}</Head>
      {o.registering && <Tabs value={registering ? "registering" : "classes"} onPick={(k) => set({ show: k === "classes" ? null : k, grade: null, section: null, q: null, page: null })} items={[["classes", "My classes"], ["registering", "Grades I register"]]} />}
      {!from.grades.length ? <div className="note warn">{registering ? "You have no grade to register." : "You have no class yet. The academic director gives teachers their classes."}</div> : <>
        <form className="filters" key={`${registering}`} onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
          <Field label="Grade"><Select value={grade} empty="Choose" onChange={(v) => set({ grade: v, section: null, page: null })} options={from.grades} /></Field>
          <Field label="Section"><Select value={section} empty={grade ? (registering ? "All sections" : "All my sections") : "Choose"} onChange={(v) => set({ section: v, page: null })} options={sections} /></Field>
          <Field label="Name, number or phone"><input name="q" defaultValue={get("q")} /></Field>
          <button disabled={!chosen}>{t("Search")}</button>
        </form>
        {!chosen ? <div className="panel">Choose a grade or a section to see its students.</div> : !list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="panel">No students match.</div> : (
          <div className="scroll"><table><thead><tr><th>Name</th><th>Student number</th><th>Sex</th><th>Section</th><th>Status</th></tr></thead>
            <tbody>{list.data.results.map((s: Data) => <tr key={s.id}><td>{s.can_open ? <Link href={`/students/${s.id}`}>{s.full_name}</Link> : s.full_name}</td><td>{s.student_no}</td><td>{s.sex}</td><td>{s.current?.section ?? (s.current ? `${s.current.grade}, no section` : "")}</td><td><Tag state={s.status}>{s.status_label}</Tag></td></tr>)}</tbody></table></div>)}
        {list.data && chosen && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}</>}
    </>
  );
}

function AllStudents() {
  const { t, has, years, date } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const year = years.find((y) => y.status === "active") ?? years[0];
  const office = has("admin", "principal", "director", "registrar", "auditor");
  const sections = useApi(year ? `sections?year=${year.id}` : null), grades = useApi("grade-levels");
  const filters = { q: get("q"), grade_level: get("grade"), section: get("section"), status: get("status"), unplaced: get("unplaced") };
  const chosen = !!(get("grade") || get("section") || get("unplaced") || get("q").trim().length > 1);
  const list = useApi(chosen ? `students${query({ ...filters, page: get("page") })}` : null);
  const { busy, run, note } = useAction();
  return (
    <>
      <Head title={t("Students")} note={chosen && list.data ? `${list.data.count} ${list.data.count === 1 ? "student" : "students"}` : undefined}>
        {office && chosen && <a className="button" href={`/api/students/export${query(filters)}`}>Download list (CSV)</a>}
        {has("registrar", "principal") && <Link className="button" href="/students/import">Import from Excel</Link>}
        {has("registrar", "principal") && <Link className="button main-button" href="/students/new">Register student</Link>}
      </Head>
      {note}
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="Grade"><Select value={get("grade")} empty="Choose" onChange={(v) => set({ grade: v, section: null, unplaced: null, page: null })} options={grades.data ?? []} /></Field>
        <Field label="Section"><Select value={get("section")} empty={get("grade") ? "All sections" : "Choose"} onChange={(v) => set({ section: v, unplaced: null, page: null })} options={(sections.data ?? []).filter((s: Data) => !get("grade") || String(s.grade_level) === get("grade")).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>
        <Field label="Status"><Select value={get("status")} empty="All" onChange={(v) => set({ status: v, page: null })} options={["active", "transferred", "withdrawn", "graduated"].map((s) => ({ id: s, name: s[0].toUpperCase() + s.slice(1) }))} /></Field>
        {office && <label className="check"><input type="checkbox" checked={!!get("unplaced")} onChange={(e) => set({ unplaced: e.target.checked ? "1" : null, section: null, grade: null, page: null })} />Without a section</label>}
        <Field label="Name, number or phone"><input name="q" key={get("q")} defaultValue={get("q")} /></Field>
        <button>{t("Search")}</button>
      </form>
      {get("unplaced") && list.data?.count > 0 && has("registrar", "principal", "director") && (
        <div className="note"><p>These students are enrolled but have no section.</p>
          <button disabled={busy} onClick={() => run(async () => { const r = await api("enrollments/auto-place", "POST", { year: year.id }); await list.reload(); return `${r.placed} students placed.${r.left ? ` ${r.left} still need a section: their grade is full, or needs a stream.` : ""}`; })}>Place them automatically</button></div>
      )}
      {!chosen ? <div className="panel">Choose a grade or a section, or search for a name, to see students.</div> : !list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="sheet">No students match.</div> : (
        <div className="scroll"><table>
          <thead><tr><th>Name</th><th>Student number</th><th>Sex</th><th>Section</th><th>Year</th>{office && <th>Registered by</th>}<th>Status</th></tr></thead>
          <tbody>{list.data.results.map((s: Data) => (
            <tr key={s.id}><td><Link href={`/students/${s.id}`}>{s.full_name}</Link></td><td>{s.student_no}</td><td>{s.sex}</td>
              <td>{s.current?.section ?? (s.current ? `${s.current.grade}, no section` : "")}</td><td>{s.current?.year}</td>{office && <td>{s.registered?.by ?? "–"}<div className="quiet">{date(s.registered?.at)}</div></td>}<td><Tag state={s.status}>{s.status_label}</Tag></td></tr>
          ))}</tbody>
        </table></div>
      )}
      {chosen && list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}
