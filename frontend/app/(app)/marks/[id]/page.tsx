"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, useAction } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

const STATES = [["draft", "Draft"], ["submitted", "Submitted"], ["reviewed", "Reviewed"], ["approved", "Approved"], ["published", "Published"]];
const key = (e: number, a: number) => `${e}:${a}`;
const textOf = (m: Data) => (!m ? "" : m.status === "absent" ? "A" : m.status === "exempt" ? "E" : num(m.score));

/** "18.5" is a mark, "A" is absent, "E" is exempt, empty is not entered. */
function parse(text: string, max: number): { status: string | null; score?: string; error?: boolean } {
  const v = text.trim().toUpperCase().replace(",", ".");
  if (!v) return { status: null };
  if (v === "A") return { status: "absent" };
  if (v === "E") return { status: "exempt" };
  if (!/^\d+(\.\d{1,2})?$/.test(v) || Number(v) > max) return { status: null, error: true };
  return { status: "scored", score: v };
}

export default function MarkSheetPage() {
  const { id } = useParams();
  const { t } = useSession();
  const grid = useApi(`sheets/${id}/grid`);
  const { busy, run, note } = useAction();
  const [cells, setCells] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const d = grid.data;
  const saved = useMemo(() => {
    const map: Record<string, string> = {};
    d?.rows.forEach((r: Data) => d.assessments.forEach((a: Data) => (map[key(r.enrollment, a.id)] = textOf(r.marks[a.id]))));
    return map;
  }, [d]);
  useEffect(() => setCells(saved), [saved]);
  const changed = Object.keys(cells).filter((k) => cells[k] !== saved[k]);
  useEffect(() => {
    if (!changed.length) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed.length]);
  if (!d) return <Loading error={grid.error} />;
  const { sheet, can, assessments, rows } = d;
  const maxOf = Object.fromEntries(assessments.map((a: Data) => [a.id, Number(a.max_mark)]));
  // In a class marked with letters the teacher picks a letter. It stands for a score, so the same rules work everywhere.
  const byLetter = d.marking === "letter";
  const letterScore = (l: Data, a: Data) => num(Math.round(Number(l.percent) * Number(a.max_mark)) / 100);
  const letterAt = (text: string, a: Data) => d.letters.find((l: Data) => Number(text) * 100 >= Number(l.min) * Number(a.max_mark));
  const wrong = Object.keys(cells).filter((k) => parse(cells[k], maxOf[k.split(":")[1]]).error);
  const missing = Object.values(cells).filter((v) => !v.trim()).length;
  const at = STATES.findIndex(([k]) => k === sheet.state);

  const save = async () => {
    await api(`sheets/${id}/marks`, "PUT", {
      marks: changed.map((k) => { const [e, a] = k.split(":").map(Number); const p = parse(cells[k], maxOf[a]); return { enrollment: e, assessment: a, status: p.status, score: p.score }; }),
    });
    await grid.reload();
  };
  const move = (step: string, text: string) => run(async () => {
    if (step === "submit" && changed.length) await save();
    await api(`sheets/${id}/move`, "POST", { step, reason });
    setReason("");
    await grid.reload();
    return text;
  });
  // Enter and the arrow keys move between students, like a paper list.
  const walk = (e: KeyboardEvent<HTMLInputElement>, row: number, col: number) => {
    const step = { Enter: [1, 0], ArrowDown: [1, 0], ArrowUp: [-1, 0] }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = document.getElementById(`m-${row + step[0]}-${col}`) as HTMLInputElement | null;
    next?.focus();
    next?.select();
  };

  return (
    <>
      <Head title={`${sheet.subject_name}, ${sheet.section_label}`} back={["/marks", "marks"]} note={`${sheet.term_name}, ${sheet.year_name}, teacher: ${sheet.teacher_name ?? "none"}${d.marking === "letter" ? "" : `, pass mark ${num(d.pass_mark)}`}`} />
      <ol className="steps">{STATES.map(([k, v], i) => <li key={k} className={i < at || sheet.state === "published" ? "done" : i === at ? "now" : ""}>{v}</li>)}</ol>
      {note}
      {sheet.state === "draft" && sheet.return_reason && <div className="note warn"><b>Returned for correction:</b> {sheet.return_reason}</div>}
      {sheet.term_status === "closed" && sheet.state === "draft" && <div className="note warn">This term is closed for mark entry.</div>}
      {can.edit && byLetter && <p>Choose a letter for each child: {d.letters.map((l: Data) => `${l.letter} ${l.remark.toLowerCase()}`).join(", ")}.</p>}
      {can.edit && !byLetter && <p>Type the mark. Type <b>A</b> for absent or <b>E</b> for exempt. Enter moves to the next student.</p>}
      {can.correct && <p>These results are published. Choose a mark to ask for a correction.</p>}
      {!assessments.length && <div className="note bad">This sheet has no assessments. Complete the assessment plan, then prepare the mark sheets again.</div>}
      <div className="scroll"><table className="register">
        <thead><tr><th>No</th><th>{t("Name")}</th>{assessments.map((a: Data) => <th key={a.id} className="num">{a.name}{!byLetter && <small>out of {num(a.max_mark)}, weight {num(a.weight)}%</small>}</th>)}{!byLetter && <th className="num">{t("Total")}<small>out of 100</small></th>}{d.marking !== "number" && <th className="num">{t("Grade")}</th>}</tr></thead>
        <tbody>{rows.map((r: Data, i: number) => (
          <tr key={r.enrollment}><td>{i + 1}</td><td>{r.name}</td>
            {assessments.map((a: Data, c: number) => {
              const k = key(r.enrollment, a.id), value = cells[k] ?? "", bad = parse(value, maxOf[a.id]).error;
              if (byLetter) {
                const now = value && !["A", "E"].includes(value) ? letterAt(value, a) : null;
                return <td key={a.id} className="num">{can.edit ? (
                  <select aria-label={`${a.name}, ${r.name}`} className={value !== saved[k] ? "changed" : ""} value={now ? now.letter : value === "A" ? "absent" : value === "E" ? "exempt" : ""}
                    onChange={(e) => { const v = e.target.value, l = d.letters.find((x: Data) => x.letter === v); setCells({ ...cells, [k]: l ? letterScore(l, a) : v === "absent" ? "A" : v === "exempt" ? "E" : "" }); }}>
                    <option value="">–</option>{d.letters.map((l: Data) => <option key={l.letter} value={l.letter}>{l.letter}</option>)}<option value="absent">Absent</option><option value="exempt">Exempt</option></select>
                ) : can.correct ? <Link href={`/corrections/new?sheet=${id}&enrollment=${r.enrollment}&assessment=${a.id}`} aria-label={`Correct ${a.name}, ${r.name}`}>{now?.letter ?? "–"}</Link> : now?.letter ?? (value === "A" ? "Absent" : value === "E" ? "Exempt" : "–")}</td>;
              }
              return <td key={a.id} className="num">{can.edit ? (
                <input id={`m-${i}-${c}`} className={`mark ${bad ? "wrong" : value !== saved[k] ? "changed" : ""}`} inputMode="decimal" autoComplete="off" aria-label={`${a.name}, ${r.name}`} aria-invalid={bad} value={value}
                  onChange={(e) => setCells({ ...cells, [k]: e.target.value })} onKeyDown={(e) => walk(e, i, c)} onFocus={(e) => e.target.select()} />
              ) : can.correct ? <Link href={`/corrections/new?sheet=${id}&enrollment=${r.enrollment}&assessment=${a.id}`} aria-label={`Correct ${a.name}, ${r.name}`}>{value || "–"}</Link> : value || "–"}</td>;
            })}
            {!byLetter && <td className={`num ${r.result?.passed === false ? "fail" : ""}`}>{r.result?.total !== null && r.result?.total !== undefined ? <b>{num(r.result.total)}</b> : r.result?.status === "exempt" ? "Exempt" : <span className="quiet" style={{ whiteSpace: "nowrap" }}>{num(r.result?.earned) || 0} so far</span>}</td>}
            {d.marking !== "number" && <td className="num"><b>{r.result?.letter}</b></td>}</tr>
        ))}</tbody>
      </table></div>
      {can.edit && (
        <div className="savebar">
          <button className="main-button" disabled={busy || !changed.length || wrong.length > 0} onClick={() => run(async () => { await save(); return "Marks saved."; })}>{changed.length ? `Save ${changed.length} change${changed.length > 1 ? "s" : ""}` : "Saved"}</button>
          <button disabled={busy || wrong.length > 0 || missing > 0} onClick={() => confirm("Submit this sheet? You cannot change marks after that unless it is returned.") && move("submit", "Submitted to the academic director.")}>Submit for review</button>
          <span role="status" className={wrong.length ? "fail" : "quiet"}>{wrong.length ? `${wrong.length} mark${wrong.length > 1 ? "s are" : " is"} above the maximum or not a number.` : missing ? `${missing} marks still empty.` : "Every mark is entered."}</span>
        </div>
      )}
      {(can.review || can.approve || can.return) && (
        <section className="sheet"><h2>Check this mark sheet</h2>
          <Field label="What should the teacher correct?" wide help="Needed only when you return the sheet."><textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <div className="actions" style={{ marginTop: "1rem" }}>
            {can.review && <button className="main-button" disabled={busy} onClick={() => move("review", "Reviewed. It now waits for the principal.")}>Mark as reviewed</button>}
            {can.approve && <button className="main-button" disabled={busy} onClick={() => move("approve", "Approved. Publish the whole section from Results.")}>Approve</button>}
            <button className="danger" disabled={busy || !reason.trim()} onClick={() => move("return", "Returned to the teacher.")}>Return to teacher</button>
          </div>
        </section>
      )}
    </>
  );
}
