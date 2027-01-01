"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Head, Loading, Select, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

const TONE: Record<string, string> = { passed: "approved", failed: "missing", absent: "absent", registered: "pending" };

export default function ExamPage() {
  const { id } = useParams();
  const { get, set } = useUrlState({ tab: "list" });
  const page = useApi(`candidates?exam=${id}`);
  const { busy, run, note } = useAction();
  const [cells, setCells] = useState<Record<number, Data>>({});
  const [chosen, setChosen] = useState<number[]>([]);
  const d = page.data;
  useEffect(() => {
    if (!d) return;
    setCells(Object.fromEntries(d.rows.filter((r: Data) => r.candidate).map((r: Data) => [r.candidate.id, { registration_no: r.candidate.registration_no, scores: { ...r.candidate.scores }, absent: r.candidate.status === "absent" }])));
    setChosen(d.rows.filter((r: Data) => !r.candidate).map((r: Data) => r.enrollment));
  }, [d]);
  if (!d) return <Loading error={page.error} />;
  const act = (work: () => Promise<string>) => run(async () => { const text = await work(); await page.reload(); return text; });
  const inList = d.rows.filter((r: Data) => r.candidate), waiting = d.rows.filter((r: Data) => !r.candidate);
  const cell = (key: number, change: Data) => setCells({ ...cells, [key]: { ...cells[key], ...change } });
  const papers = d.exam.subjects, tab = get("tab");
  return (
    <>
      <Head title={d.exam.name} back={["/public-exams", "public exams"]} note={`Pass mark ${num(d.exam.pass_percent)}%. ${d.exam.state_label}.`}>{inList.length > 0 && <a className="button" href={`/api/candidates?exam=${id}&csv=1`}>Download (CSV)</a>}</Head>
      {d.exam.grade === 12 && <Tabs items={[["list", "Candidates and results"], ["next", "After Grade 12"]]} value={tab} onPick={(k) => set({ tab: k })} />}
      {note}
      {!d.year && <div className="note warn">Your school has no academic year {d.exam.ec_year} E.C., so there are no students to register.</div>}
      {tab === "next" && d.exam.grade === 12 ? <Next rows={inList} paths={d.paths} may={d.can_place} reload={page.reload} /> : <>
        {d.can_register && waiting.length > 0 && (
          <section className="panel"><h2>Register students</h2>
            <div className="scroll"><table><thead><tr><th style={{ width: "3rem" }}><input type="checkbox" aria-label="All students" checked={chosen.length === waiting.length} onChange={(e) => setChosen(e.target.checked ? waiting.map((r: Data) => r.enrollment) : [])} /></th><th>Name</th><th>Section</th></tr></thead>
              <tbody>{waiting.map((r: Data) => <tr key={r.enrollment}><td><input type="checkbox" aria-label={r.name} checked={chosen.includes(r.enrollment)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.enrollment] : chosen.filter((x) => x !== r.enrollment))} /></td><td>{r.name} <span className="quiet">{r.student_no}</span></td><td>{r.section}</td></tr>)}</tbody></table></div>
            <button className="main-button" disabled={busy || !chosen.length} onClick={() => act(async () => { const x = await api("candidates", "POST", { exam: Number(id), enrollments: chosen }); return `${x.registered} students registered.`; })}>Register {chosen.length} students</button></section>
        )}
        {inList.length === 0 ? <div className="panel">No student is registered yet.</div> : <>
          {d.can_enter && <p>Enter every paper. Total, percent and result are worked out when you save.</p>}
          {!d.can_enter && d.can_register && <div className="note">Now you can register students and enter registration numbers. Results open when the platform administrator changes the step.</div>}
          <div className="scroll"><table className="register"><thead><tr><th>No</th><th>Name</th><th>Registration number</th>{papers.map((p: Data) => <th key={p.name} className="num">{p.name}<small>out of {p.max}</small></th>)}{d.can_enter && <th>Absent</th>}<th className="num">Total</th><th className="num">Percent</th><th>Result</th></tr></thead>
            <tbody>{inList.map((r: Data, i: number) => { const c = r.candidate, v = cells[c.id] ?? { registration_no: "", scores: {} }; return (
              <tr key={c.id}><td>{i + 1}</td><td><Link href={`/students/${r.student}?tab=exams`}>{r.name}</Link><div className="quiet">{r.section}</div></td>
                <td>{d.can_register ? <input aria-label={`Registration number of ${r.name}`} size={12} value={v.registration_no} onChange={(e) => cell(c.id, { registration_no: e.target.value })} /> : c.registration_no}</td>
                {papers.map((p: Data) => { const has = r.papers.some((x: Data) => x.name === p.name); const text = String(v.scores[p.name] ?? ""); const bad = text !== "" && !(Number(text) >= 0 && Number(text) <= p.max); return <td key={p.name} className="num">{!has ? <span className="quiet">–</span> : d.can_enter ? <input className={`mark ${bad ? "wrong" : ""}`} inputMode="decimal" aria-label={`${p.name}, ${r.name}`} aria-invalid={bad} disabled={v.absent} value={v.absent ? "" : text} onChange={(e) => cell(c.id, { scores: { ...v.scores, [p.name]: e.target.value } })} /> : num(c.scores[p.name]) || "–"}</td>; })}
                {d.can_enter && <td><input type="checkbox" aria-label={`${r.name} was absent`} checked={!!v.absent} onChange={(e) => cell(c.id, { absent: e.target.checked })} /></td>}
                <td className="num">{c.total !== null ? `${num(c.total)} of ${num(c.out_of)}` : "–"}</td><td className="num"><b>{c.percent !== null ? `${num(c.percent)}%` : "–"}</b></td><td><Tag state={TONE[c.status]}>{c.status_label}</Tag></td></tr>); })}</tbody></table></div>
          {d.can_register && <div className="savebar"><button className="main-button" disabled={busy} onClick={() => act(async () => { const x = await api("candidates", "PUT", { exam: Number(id), rows: Object.entries(cells).map(([k, v]) => ({ id: Number(k), registration_no: v.registration_no, ...(d.can_enter ? { scores: v.scores, absent: v.absent } : {}) })) }); return x.saved ? `Saved ${x.saved} students.` : "Nothing was changed."; })}>Save</button></div>}
        </>}
      </>}
    </>
  );
}

function Next({ rows, paths, may, reload }: { rows: Data[]; paths: Data[]; may: boolean; reload: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  const [edit, setEdit] = useState<Data>(null);
  if (!rows.length) return <div className="panel">No student is registered yet.</div>;
  return (
    <>
      {note}
      <p>Record where each student goes after the national exam. University needs a passing result.</p>
      <div className="scroll"><table><thead><tr><th>Student</th><th className="num">Percent</th><th>Result</th><th>Next step</th><th>Institution</th><th>Field of study</th>{may && <th />}</tr></thead>
        <tbody>{rows.map((r) => { const c = r.candidate, on = edit?.id === c.id; return (
          <tr key={c.id}><td><b>{r.name}</b><div className="quiet">{r.stream}</div></td><td className="num">{c.percent !== null ? `${num(c.percent)}%` : "–"}</td><td><Tag state={TONE[c.status]}>{c.status_label}</Tag></td>
            {on ? <><td><Select aria-label="Next step" value={edit.path} empty="Not decided" onChange={(v) => setEdit({ ...edit, path: v })} options={paths.filter((p) => p.id !== "university" || c.status === "passed")} /></td><td><input aria-label="Institution" value={edit.institution} onChange={(e) => setEdit({ ...edit, institution: e.target.value })} /></td><td><input aria-label="Field of study" value={edit.field_of_study} onChange={(e) => setEdit({ ...edit, field_of_study: e.target.value })} /></td></> : <><td>{c.path_label || "–"}</td><td>{c.institution}</td><td>{c.field_of_study}</td></>}
            {may && <td>{on ? <span className="actions"><button className="main-button small-button" disabled={busy} onClick={() => run(async () => { await api(`candidates/${c.id}`, "PATCH", edit); await reload(); setEdit(null); return "Saved."; })}>Save</button><button className="small-button" onClick={() => setEdit(null)}>Cancel</button></span> : <button className="small-button" onClick={() => setEdit({ id: c.id, path: c.path, institution: c.institution, field_of_study: c.field_of_study })}>Change</button>}</td>}</tr>); })}</tbody></table></div>
    </>
  );
}
