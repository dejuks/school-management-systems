"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Select, Tag, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

export default function Students() {
  const { t, has, years, date } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const year = years.find((y) => y.status === "active") ?? years[0];
  const office = has("admin", "principal", "director", "registrar", "auditor");
  const sections = useApi(year ? `sections?year=${year.id}${office ? "" : "&mine=1"}` : null);
  const filters = { q: get("q"), section: get("section"), status: get("status"), unplaced: get("unplaced") };
  const list = useApi(`students${query({ ...filters, page: get("page") })}`);
  const { busy, run, note } = useAction();
  return (
    <>
      <Head title={t("Students")} note={list.data && `${list.data.count} students`}>
        {office && <a className="button" href={`/api/students/export${query(filters)}`}>Download list (CSV)</a>}
        {has("registrar", "principal") && <Link className="button" href="/students/import">Import from Excel</Link>}
        {has("registrar", "principal", "teacher") && <Link className="button main-button" href="/students/new">Register student</Link>}
      </Head>
      {note}
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="Name, number or phone"><input name="q" defaultValue={get("q")} /></Field>
        <button>{t("Search")}</button>
        <Field label="Section"><Select value={get("section")} empty="All sections" onChange={(v) => set({ section: v, unplaced: null, page: null })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>
        <Field label="Status"><Select value={get("status")} empty="All" onChange={(v) => set({ status: v, page: null })} options={["active", "transferred", "withdrawn", "graduated"].map((s) => ({ id: s, name: s[0].toUpperCase() + s.slice(1) }))} /></Field>
        {office && <label className="check"><input type="checkbox" checked={!!get("unplaced")} onChange={(e) => set({ unplaced: e.target.checked ? "1" : null, section: null, page: null })} />Without a section</label>}
      </form>
      {get("unplaced") && list.data?.count > 0 && has("registrar", "principal", "director") && (
        <div className="note"><p>These students are enrolled but have no section.</p>
          <button disabled={busy} onClick={() => run(async () => { const r = await api("enrollments/auto-place", "POST", { year: year.id }); await list.reload(); return `${r.placed} students placed.${r.left ? ` ${r.left} still need a section: their grade is full, or needs a stream.` : ""}`; })}>Place them automatically</button></div>
      )}
      {!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="sheet">No students match.</div> : (
        <div className="scroll"><table>
          <thead><tr><th>Name</th><th>Student number</th><th>Sex</th><th>Section</th><th>Year</th>{office && <th>Registered by</th>}<th>Status</th></tr></thead>
          <tbody>{list.data.results.map((s: Data) => (
            <tr key={s.id}><td><Link href={`/students/${s.id}`}>{s.full_name}</Link></td><td>{s.student_no}</td><td>{s.sex}</td>
              <td>{s.current?.section ?? (s.current ? `${s.current.grade}, no section` : "")}</td><td>{s.current?.year}</td>{office && <td>{s.registered?.by ?? "–"}<div className="quiet">{date(s.registered?.at)}</div></td>}<td><Tag state={s.status}>{s.status_label}</Tag></td></tr>
          ))}</tbody>
        </table></div>
      )}
      {list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}
