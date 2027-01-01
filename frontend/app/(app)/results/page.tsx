"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AiComments } from "@/components/ai";
import { letterOf, score } from "@/components/school-bits";
import { useSession } from "@/components/session";
import { Head, Loading, Tag, useAction, useClassPicker } from "@/components/ui";
import { api, num, query, useApi, type Data } from "@/lib/api";

export default function Results() {
  const { t, school } = useSession();
  const { section, term, picker, none } = useClassPicker({ term: true, mine: true });
  const where = section && term ? query({ section: section.id, term: term.id }) : null;
  const results = useApi(where && `results/section${where}`);
  const { busy, run, note, setMessage } = useAction();
  const [notes, setNotes] = useState<Record<number, { conduct: string; comment: string }>>({});
  const d = results.data;
  useEffect(() => {
    if (d) setNotes(Object.fromEntries(d.rows.map((r: Data) => [r.enrollment, { conduct: r.conduct, comment: r.comment }])));
  }, [d]);
  useEffect(() => setMessage(null), [where]);
  return (
    <>
      <Head title={t("Results")} note={d && `${d.section}, ${d.term}${d.class_average !== null ? `. Class average ${d.marking === "letter" ? letterOf(d.letters, d.class_average) : num(d.class_average)}` : ""}`}>
        {d?.rows.length > 0 && <a className="button" href={`/api/results/section/export${where}`}>Download (CSV)</a>}
        {d?.published && <a className="button" href={`/api/report-cards/section?section=${section.id}`} target="_blank">Print all report cards</a>}
        {d?.can_publish && !d.published && <button className="main-button" disabled={busy || !d.ready} onClick={() => confirm(`Publish ${d.term} for ${d.section}? Parents and students will see the results.`) && run(async () => { await api("results/section/publish", "POST", { section: section.id, term: term.id }); await results.reload(); return "Published. Families are notified."; })}>Publish results</button>}
      </Head>
      <div className="filters">{picker}</div>
      {note}
      {none && <div className="sheet">You have no sections in this year.</div>}
      {section && (!d ? <Loading error={results.error} /> : !d.sheets.length ? <div className="sheet">This term has no mark sheets yet. The academic director prepares them on the <Link href="/marks">Marks</Link> page.</div> : (
        <>
          {d.published ? <div className="note good">Published. Parents and students can see these results.</div> : !d.ready && <div className="note">Results can be published when every subject is approved. Still open: {d.sheets.filter((s: Data) => s.state !== "approved").map((s: Data) => `${s.subject} (${s.state_label.toLowerCase()})`).join(", ") || "some subjects have no mark sheet"}.</div>}
          <div className="scroll"><table className="register">
            <thead><tr><th>No</th><th>{t("Name")}</th>{d.sheets.map((s: Data) => <th key={s.id} className="num" title={`${s.subject}: ${s.state_label}`}><Link href={`/marks/${s.id}`}>{s.code}</Link></th>)}{d.marking !== "letter" && <th className="num">{t("Total")}</th>}<th className="num">{t("Average")}</th>{school.show_rank && d.marking !== "letter" && <th className="num">{t("Rank")}</th>}{d.marking !== "letter" && <th className="num">Failed</th>}<th className="num">{t("Attendance")}</th><th>{t("Conduct")}</th><th>Comment</th></tr></thead>
            <tbody>{d.rows.map((r: Data, i: number) => {
              const n = notes[r.enrollment] ?? { conduct: "", comment: "" };
              return (
                <tr key={r.enrollment}><td>{i + 1}</td><td><Link href={`/students/${r.student}?tab=results`}>{r.name}</Link></td>
                  {d.sheets.map((s: Data) => { const c = r.subjects[s.id]; return <td key={s.id} className={`num ${c?.passed === false ? "fail" : ""}`}>{!c ? "" : score(d.marking, c.total, c.letter, c.status)}</td>; })}
                  {d.marking !== "letter" && <td className="num">{num(r.total) || "–"}</td>}<td className="num"><b>{(d.marking === "letter" ? letterOf(d.letters, r.average) : num(r.average)) || "–"}</b></td>{school.show_rank && d.marking !== "letter" && <td className="num">{r.rank ?? "–"}</td>}{d.marking !== "letter" && <td className="num">{r.failed ?? ""}</td>}<td className="num">{r.attendance ? `${r.attendance}%` : "–"}</td>
                  <td>{d.can_comment ? <select aria-label={`Conduct of ${r.name}`} value={n.conduct} onChange={(e) => setNotes({ ...notes, [r.enrollment]: { ...n, conduct: e.target.value } })}><option value="">–</option>{["A", "B", "C", "D"].map((x) => <option key={x}>{x}</option>)}</select> : r.conduct}</td>
                  <td>{d.can_comment ? <textarea className="comment" rows={2} aria-label={`Comment for ${r.name}`} maxLength={300} value={n.comment} onChange={(e) => setNotes({ ...notes, [r.enrollment]: { ...n, comment: e.target.value } })} /> : r.comment}</td></tr>
              );
            })}</tbody>
          </table></div>
          {d.can_comment && <AiComments section={section.id} term={term.id} empty={d.rows.filter((r: Data) => !notes[r.enrollment]?.comment.trim()).map((r: Data) => r.enrollment)} onMade={(rows) => setNotes((old) => ({ ...old, ...Object.fromEntries(rows.filter((r) => !old[r.enrollment]?.comment.trim()).map((r) => [r.enrollment, { conduct: old[r.enrollment]?.conduct ?? "", comment: r.comment }])) }))} />}
          {d.can_comment && <div className="savebar"><button className="main-button" disabled={busy} onClick={() => run(async () => { await api("results/section/comments", "PUT", { section: section.id, term: term.id, rows: Object.entries(notes).map(([k, v]) => ({ enrollment: Number(k), ...v })) }); return "Conduct and comments saved."; })}>Save conduct and comments</button><span className="quiet">Add them before the results are published.</span></div>}
          <div className="actions" style={{ marginTop: "1rem" }}>{d.sheets.map((s: Data) => <Tag key={s.id} state={s.state}>{s.code}: {s.state_label}</Tag>)}</div>
        </>
      ))}
    </>
  );
}
