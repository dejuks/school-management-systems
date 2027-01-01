"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, Tag, useAction, useClassPicker, useUrlState } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

const LABELS: Record<string, string> = { promoted: "Promoted", conditional: "Promoted on condition", repeat: "Repeat the grade", graduated: "Graduated" };

function Decide({ row, isFinal, done }: { row: Data; isFinal: boolean; done: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  const { set } = useUrlState();
  const [decision, setDecision] = useState(row.result.decision);
  const [reason, setReason] = useState(row.result.reason);
  const options = isFinal ? ["graduated", "repeat"] : ["promoted", "conditional", "repeat"];
  return (
    <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("promotion/decide", "POST", { result: row.result.id, decision, reason }); await done(); set({ student: null }); }); }}>
      <h2>Decision for {row.name}</h2>
      {note}
      <dl className="facts" style={{ marginBottom: "1rem" }}><dt>The rule suggests</dt><dd>{row.result.suggested_label}</dd><dt>Because</dt><dd>{row.result.explanation}</dd></dl>
      <div className="form">
        <Field label="Decision"><Select value={decision} onChange={setDecision} options={options.map((o) => ({ id: o, name: LABELS[o] }))} /></Field>
        {decision !== row.result.suggested && <Field label="Reason" wide help="Required because this differs from the rule. It is kept in the activity log."><textarea required value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
      </div>
      <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Save decision</button><button type="button" onClick={() => set({ student: null })}>Cancel</button></div>
    </form>
  );
}

export default function Promotion() {
  const { t } = useSession();
  const { get, set } = useUrlState();
  const { section, picker, none } = useClassPicker();
  const board = useApi(section ? `promotion?section=${section.id}` : null);
  const { busy, run, note } = useAction();
  const d = board.data;
  const post = (step: string, text: (r: Data) => string) => run(async () => { const r = await api(`promotion/${step}`, "POST", { section: section.id }); await board.reload(); return text(r); });
  const count = (state: string) => d?.rows.filter((r: Data) => r.result?.state === state).length ?? 0;
  const incomplete = d?.rows.filter((r: Data) => r.result?.decision === "incomplete").length ?? 0;
  const chosen = d?.rows.find((r: Data) => String(r.enrollment) === get("student") && r.result?.state === "calculated" && r.result.decision !== "incomplete");
  const calculated = d?.rows.some((r: Data) => r.result);
  const step = !d ? 0 : d.waiting_terms.length ? 0 : !calculated ? 1 : count("calculated") - incomplete > 0 ? 2 : count("approved") ? 3 : 4;
  return (
    <>
      <Head title={t("Promotion")} note={d && `${d.section}, ${d.year}`} />
      <div className="filters">{picker}</div>
      {none && <div className="sheet">This year has no sections.</div>}
      {section && (!d ? <Loading error={board.error} /> : chosen ? <Decide key={chosen.enrollment} row={chosen} isFinal={d.is_final} done={board.reload} /> : (
        <>
          <ol className="steps">{["All terms published", "Calculate the year", "Check and approve", "Move to next year"].map((x, i) => <li key={x} className={i < step ? "done" : i === step ? "now" : ""}>{x}</li>)}</ol>
          {note}
          {d.waiting_terms.length > 0 && <div className="note warn">Publish {d.waiting_terms.join(" and ")} on the <Link href="/results">Results</Link> page first. Promotion uses the whole year.</div>}
          {!d.rule ? <div className="note bad">There is no promotion rule for this grade. Add one in <Link href="/setup?tab=promotion">School setup</Link>.</div> : (
            <div className="sheet"><h2>Rule for {d.grade}</h2>
              <p style={{ margin: 0 }}>{d.rule.automatic ? "Every student in this grade is promoted." : <>
                {d.is_final ? "Graduates" : "Promoted"} with an average of {num(d.rule.min_average)} or more, at most {d.rule.max_failed} failed subject{d.rule.max_failed === 1 ? "" : "s"} and at least {num(d.rule.min_attendance)}% attendance.
                {d.rule.allow_conditional && !d.is_final && ` Promoted on condition with ${num(d.rule.conditional_min_average)} or more and at most ${d.rule.conditional_max_failed} failed.`}
                {d.rule.needs_exam && " The student must also pass the public exam of this grade."}
                {d.rule.must_pass.length > 0 && ` Must pass ${d.rule.must_pass.join(", ")}.`}</>}</p>
            </div>
          )}
          {d.can_decide && !d.year_closed && !d.waiting_terms.length && d.rule && (
            <div className="actions" style={{ marginBottom: "1rem" }}>
              {step < 4 && <button className={step === 1 ? "main-button" : ""} disabled={busy} onClick={() => post("calculate", () => "The yearly results are calculated.")}>{calculated ? "Calculate again" : "Calculate the year"}</button>}
              {d.can_approve && step === 2 && <button className="main-button" disabled={busy} onClick={() => confirm("Approve these decisions? After that, marks of these students cannot change.") && post("approve", (r) => `${r.approved} decisions approved.${r.incomplete ? ` ${r.incomplete} are incomplete and still wait.` : ""}`)}>Approve decisions</button>}
              {d.can_approve && count("approved") > 0 && <button className="main-button" disabled={busy} onClick={() => confirm(d.is_final ? "Complete the year for these students?" : `Move these students to ${d.next_year ?? "the next year"}?`) && post("apply", (r) => [r.moved && `${r.moved} students enrolled in ${d.next_year}`, r.graduated && `${r.graduated} graduated`, r.without_section && `${r.without_section} need a section`].filter(Boolean).join(", ") + ".")}>{d.is_final ? "Graduate and finish the year" : `Move to ${d.next_year ?? "next year"}`}</button>}
            </div>
          )}
          {step === 3 && !d.next_year && <div className="note warn">Create the next academic year first: open <Link href="/setup?tab=years">School setup</Link> and copy this year.</div>}
          <div className="scroll"><table className="register">
            <thead><tr><th>No</th><th>{t("Name")}</th><th className="num">{t("Average")}</th><th className="num">{t("Rank")}</th><th className="num">Failed</th><th className="num">{t("Attendance")}</th><th>Decision</th><th>Why</th><th>State</th></tr></thead>
            <tbody>{d.rows.map((r: Data, i: number) => (
              <tr key={r.enrollment}><td>{i + 1}</td><td><Link href={`/students/${r.student}?tab=results`}>{r.name}</Link></td>
                {r.result ? <>
                  <td className="num"><b>{num(r.result.average) || "–"}</b></td><td className="num">{r.result.rank ?? "–"}</td><td className="num">{r.result.failed}</td><td className="num">{r.result.attendance !== null ? `${num(r.result.attendance)}%` : "–"}</td>
                  <td><Tag state={r.result.decision}>{t(r.result.decision_label)}</Tag></td>
                  <td>{r.result.reason ? <>{r.result.reason}<div className="quiet">Rule: {r.result.suggested_label}</div></> : r.result.explanation}</td>
                  <td>{r.result.state === "calculated" && d.can_decide && r.result.decision !== "incomplete" ? <button className="plain" onClick={() => set({ student: String(r.enrollment) })}>Change</button> : r.result.state_label}</td>
                </> : <td colSpan={7} className="quiet">Not calculated</td>}</tr>
            ))}</tbody>
          </table></div>
        </>
      ))}
    </>
  );
}
