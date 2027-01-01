"use client";

import { useState } from "react";
import { num, useApi, type Data } from "@/lib/api";
import { letterOf } from "./school-bits";
import { useSession } from "./session";
import { Loading, Tag } from "./ui";

const shown = (a: Data) => (a.status === "scored" ? num(a.score) : a.status === "absent" ? "Absent" : a.status === "exempt" ? "Exempt" : "–");

function Term({ term, marking, letters }: { term: Data; marking: string; letters: Data[] }) {
  const byLetter = marking === "letter";
  const { t, school } = useSession();
  if (!term.subjects.length) return <p className="quiet">{term.name}: results are not published yet.</p>;
  const names: string[] = [];
  term.subjects.forEach((s: Data) => s.assessments.forEach((a: Data) => !names.includes(a.name) && names.push(a.name)));
  const r = term.result;
  return (
    <section>
      <h2>{term.name} {!term.published && <Tag state="pending">Not published</Tag>}</h2>
      <div className="scroll"><table>
        <thead><tr><th>{t("Subject")}</th>{names.map((n) => <th key={n} className="num">{n}</th>)}{!byLetter && <th className="num">{t("Total")}</th>}{marking !== "number" && <><th className="num">{t("Grade")}</th><th>Remark</th></>}</tr></thead>
        <tbody>{term.subjects.map((s: Data) => (
          <tr key={s.id}><td>{s.name}</td>
            {names.map((n) => { const a = s.assessments.find((x: Data) => x.name === n); return <td key={n} className="num">{a ? byLetter ? (a.status === "scored" ? letterOf(letters, (Number(a.score) * 100) / Number(a.max_mark)) : shown(a)) : <>{shown(a)}<span className="quiet">/{num(a.max_mark)}</span></> : ""}</td>; })}
            {!byLetter && <td className={`num ${s.passed === false ? "fail" : ""}`}><b>{s.total !== null ? num(s.total) : s.status === "exempt" ? "Exempt" : "Incomplete"}</b></td>}{marking !== "number" && <><td className="num"><b>{s.letter}</b></td><td>{s.remark}</td></>}</tr>
        ))}</tbody>
      </table></div>
      {r && <div className="totals">
        <div><b>{(byLetter ? letterOf(letters, r.average) : num(r.average)) || "–"}</b>{t("Average")}</div>{!byLetter && <div><b>{num(r.total) || "–"}</b>{t("Total")}</div>}
        {school.show_rank && !byLetter && <div><b>{r.rank ? `${r.rank} of ${r.ranked_of}` : "–"}</b>{t("Rank")}</div>}
        <div><b>{r.failed}</b>Failed subjects</div><div><b>{term.attendance ? `${term.attendance.percent}%` : "–"}</b>{t("Attendance")}</div><div><b>{r.conduct || "–"}</b>{t("Conduct")}</div>
      </div>}
      {r?.comment && <div className="note">Homeroom teacher: {r.comment}</div>}
    </section>
  );
}

export function ResultsView({ student }: { student: string | number }) {
  const { t } = useSession();
  const results = useApi(`results/student/${student}`);
  const [pick, setPick] = useState(0);
  if (!results.data) return <Loading error={results.error} />;
  const years = results.data.years;
  if (!years.length) return <div className="sheet">There are no results yet.</div>;
  const y = years[pick];
  const published = y.terms.some((x: Data) => x.published);
  return (
    <>
      {years.length > 1 && <div className="tabs">{years.map((x: Data, i: number) => <button key={x.enrollment} aria-pressed={i === pick} onClick={() => setPick(i)}>{x.grade}, {x.year}</button>)}</div>}
      <div className="head"><h2 style={{ margin: 0 }}>{y.section ?? y.grade}, {y.year}</h2>
        {published && <a className="button" href={`/api/report-cards/${y.enrollment}`} target="_blank">{t("Download report card")}</a>}</div>
      {y.annual && (
        <section className="sheet"><h2>Yearly result</h2>
          <p><Tag state={y.annual.decision}>{t(y.annual.decision_label)}</Tag> {t("Average")} <b>{(y.marking === "letter" ? letterOf(y.letters, y.annual.average) : num(y.annual.average)) || "–"}</b>{y.annual.rank ? `, rank ${y.annual.rank} of ${y.annual.ranked_of}` : ""}. {y.annual.explanation}</p>
          <table><thead><tr><th>{t("Subject")}</th>{y.marking !== "letter" && <th className="num">{t("Total")}</th>}{y.marking !== "number" && <th className="num">{t("Grade")}</th>}</tr></thead>
            <tbody>{y.annual.subjects.map((s: Data) => <tr key={s.name}><td>{s.name}</td>{y.marking !== "letter" && <td className={`num ${s.passed === false ? "fail" : ""}`}>{num(s.total) || "–"}</td>}{y.marking !== "number" && <td className="num">{s.letter}</td>}</tr>)}</tbody></table>
        </section>
      )}
      {y.terms.map((x: Data) => <Term key={x.id} term={x} marking={y.marking} letters={y.letters} />)}
    </>
  );
}
