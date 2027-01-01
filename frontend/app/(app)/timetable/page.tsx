"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export default function Timetable() {
  const { t, has, user, years } = useSession();
  const { get, set } = useUrlState();
  const staff = has("admin", "principal", "director", "registrar", "auditor", "teacher"), canEdit = has("admin", "principal", "director");
  const year = years.find((y) => y.status === "active") ?? years[0];
  const sections = useApi(staff && year ? `sections?year=${year.id}${has("admin", "principal", "director", "registrar", "auditor") ? "" : "&mine=1"}` : null);
  const children = useApi(staff ? null : "portal/children");
  const choices = staff ? (sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label })) : (children.data ?? []).filter((c: Data) => c.current?.section_id).map((c: Data) => ({ id: c.current.section_id, name: `${c.full_name}, ${c.current.section}` }));
  const own = has("teacher") && get("section") === "" && !canEdit;
  const section = get("section") || (own ? "" : choices[0]?.id);
  const slots = useApi(own && year ? `timetable${query({ teacher: user.id, year: year.id })}` : section ? `timetable${query({ section })}` : null);
  const assignments = useApi(canEdit && section ? `assignments${query({ section })}` : null);
  const { busy, run, note } = useAction();
  const [form, setForm] = useState({ assignment: "", day: "1", period: "1" });
  const at = (day: number, period: number) => (slots.data ?? []).filter((s: Data) => s.day === day && s.period === period);
  const last = Math.max(7, ...(slots.data ?? []).map((s: Data) => s.period));
  const days = (slots.data ?? []).some((s: Data) => s.day === 6) ? 6 : 5;
  return (
    <>
      <Head title={t("Class timetable")} />
      <div className="filters"><Field label="Show"><Select value={section} onChange={(v) => set({ section: v })} empty={has("teacher") && !canEdit ? "My lessons" : undefined} options={choices} /></Field></div>
      {note}
      {canEdit && section && (
        <form className="filters" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("timetable", "POST", form); await slots.reload(); return "Lesson added."; }); }}>
          <Field label="Subject"><Select required empty="Choose" value={form.assignment} onChange={(v) => setForm({ ...form, assignment: v })} options={(assignments.data ?? []).map((a: Data) => ({ id: a.id, name: `${a.subject_name}, ${a.teacher_name ?? "no teacher"}` }))} /></Field>
          <Field label="Day"><Select value={form.day} onChange={(v) => setForm({ ...form, day: v })} options={DAYS.map((name, i) => ({ id: i + 1, name }))} /></Field>
          <Field label="Period"><input type="number" min="1" max="12" value={form.period} onChange={(e) => setForm({ ...form, period: e.target.value })} /></Field>
          <button className="main-button" disabled={busy}>Add lesson</button>
        </form>
      )}
      {!section && !own ? <div className="sheet">There is no class to show yet.</div> : !slots.data ? <Loading error={slots.error} /> : (
        <div className="scroll"><table className="week">
          <thead><tr><th>Period</th>{DAYS.slice(0, days).map((d) => <th key={d}>{d}</th>)}</tr></thead>
          <tbody>{Array.from({ length: last }, (_, p) => (
            <tr key={p}><td style={{ minWidth: 0 }} className="num">{p + 1}</td>{DAYS.slice(0, days).map((d, i) => <td key={d}>{at(i + 1, p + 1).map((s: Data) => (
              <div key={s.id}><b>{s.subject_name}</b><span className="quiet">{own ? s.section_label : s.teacher_name}</span>
                {canEdit && <button className="plain" disabled={busy} aria-label={`Remove ${s.subject_name}, ${d} period ${p + 1}`} onClick={() => run(async () => { await api(`timetable/${s.id}`, "DELETE"); await slots.reload(); })}>Remove</button>}</div>
            ))}</td>)}</tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}
