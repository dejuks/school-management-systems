"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, Tag, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const STATES = [["", "All"], ["draft", "Draft"], ["submitted", "Submitted"], ["reviewed", "Reviewed"], ["approved", "Approved"], ["published", "Published"]];

export default function Marks() {
  const { t, years, has } = useSession();
  const { get, set } = useUrlState();
  const year = years.find((y) => String(y.id) === get("year")) ?? years.find((y) => y.status === "active") ?? years[0];
  const sheets = useApi(year ? `sheets${query({ year: year.id, term: get("term"), section: get("section"), state: get("state") })}` : null);
  const sections = useApi(year ? `sections?year=${year.id}${has("admin", "principal", "director", "registrar", "auditor") ? "" : "&mine=1"}` : null);
  const { busy, run, note } = useAction();
  const open = (year?.terms ?? []).filter((x: Data) => x.status === "open");
  return (
    <>
      <Head title={t("Marks")} note="Teachers fill in and submit, the director reviews, the principal approves." />
      {has("admin", "principal", "director") && open.length > 0 && (
        <div className="note"><p>Mark sheets are created from the assessment plan. Prepare them again after you add subjects or teachers: existing marks are kept.</p>
          <div className="actions">{open.map((x: Data) => <button key={x.id} disabled={busy} onClick={() => run(async () => { const r = await api("sheets/prepare", "POST", { term: x.id }); await sheets.reload(); return r.created ? `${r.created} mark sheets created for ${x.name}.` : `All ${r.total} mark sheets of ${x.name} are ready.`; })}>Prepare {x.name}</button>)}</div></div>
      )}
      {note}
      <div className="tabs">{STATES.map(([k, v]) => <button key={k} aria-pressed={get("state") === k} onClick={() => set({ state: k })}>{v}</button>)}</div>
      <div className="filters">
        <Field label="Academic year"><Select value={year?.id} onChange={(v) => set({ year: v, term: null, section: null })} options={years} /></Field>
        <Field label="Term"><Select value={get("term")} empty="All terms" onChange={(v) => set({ term: v })} options={year?.terms ?? []} /></Field>
        <Field label="Section"><Select value={get("section")} empty="All sections" onChange={(v) => set({ section: v })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>
      </div>
      {!sheets.data ? <Loading error={sheets.error} /> : !sheets.data.length ? <div className="sheet">No mark sheets match. {has("teacher") && "They appear here when the director prepares them."}</div> : (
        <div className="scroll"><table><thead><tr><th>Subject</th><th>Section</th><th>Term</th><th>Teacher</th><th>State</th></tr></thead>
          <tbody>{sheets.data.map((s: Data) => <tr key={s.id}><td><Link href={`/marks/${s.id}`}>{s.subject_name}</Link></td><td>{s.section_label}</td><td>{s.term_name}</td><td>{s.teacher_name ?? <span className="fail">No teacher</span>}</td><td><Tag state={s.state}>{s.state_label}</Tag> {s.return_reason && s.state === "draft" && <Tag state="late">Returned</Tag>}</td></tr>)}</tbody></table></div>
      )}
    </>
  );
}
