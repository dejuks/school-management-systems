"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, useAction, useClassPicker, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const CODES = [["present", "Present"], ["absent", "Absent"], ["late", "Late"], ["excused", "Excused"], ["sick", "Sick"], ["activity", "Activity"]];

export default function Attendance() {
  const { t, has, date: show } = useSession();
  const { get, set } = useUrlState({ date: today(), view: "day" });
  const { section, term, picker, none } = useClassPicker({ term: get("view") === "summary", mine: true });
  const day = get("view") === "day";
  const register = useApi(section && day ? `attendance${query({ section: section.id, date: get("date") })}` : null);
  const totals = useApi(section && !day ? `attendance/summary${query({ section: section.id, term: term?.id })}` : null);
  const [marks, setMarks] = useState<Record<number, string>>({});
  const [reason, setReason] = useState("");
  const { busy, run, note, setMessage } = useAction();
  const d = register.data;
  useEffect(() => {
    if (d) setMarks(Object.fromEntries(d.rows.map((r: Data) => [r.enrollment, r.status ?? (r.leave ? "excused" : "present")])));
  }, [d]);
  useEffect(() => setMessage(null), [section?.id, get("date")]);
  const supervisor = has("principal", "director");
  const canEdit = supervisor || (has("teacher") && !d?.locked);
  const count = (s: string) => Object.values(marks).filter((x) => x === s).length;
  return (
    <>
      <Head title={t("Attendance")} note={day ? show(get("date")) : "Totals per student"}><Link className="button" href="/scan">Scan ID cards</Link></Head>
      <div className="tabs"><button aria-pressed={day} onClick={() => set({ view: null })}>Daily register</button><button aria-pressed={!day} onClick={() => set({ view: "summary" })}>Term totals</button></div>
      <div className="filters">{picker}{day && <Field label="Date"><input type="date" max={today()} value={get("date")} onChange={(e) => set({ date: e.target.value })} /></Field>}</div>
      {note}
      {none && <div className="sheet">You have no sections in this year.</div>}
      {day && section && (!d ? <Loading error={register.error} /> : (
        <>
          {d.locked && <div className="note warn">This day is locked. {supervisor ? "You can correct it if you give a reason." : "Ask the academic director to correct it."}</div>}
          {!d.submitted && canEdit && <div className="note">Not recorded yet. Everyone starts as present: change only those who are not, then save.</div>}
          <div className="scroll"><table className="register">
            <thead><tr><th>No</th><th>{t("Name")}</th><th>Status</th></tr></thead>
            <tbody>{d.rows.map((r: Data, i: number) => (
              <tr key={r.enrollment}><td>{i + 1}</td><td>{r.name}{r.leave && <div className="quiet">Approved leave</div>}</td>
                <td><div className="choices" role="group" aria-label={`Attendance of ${r.name}`}>{CODES.map(([k, v]) => (
                  <button key={k} type="button" className={k} disabled={!canEdit} aria-pressed={(d.submitted || canEdit) && marks[r.enrollment] === k} onClick={() => setMarks({ ...marks, [r.enrollment]: k })}>{t(v)}</button>
                ))}</div></td></tr>
            ))}</tbody>
          </table></div>
          {canEdit && d.rows.length > 0 && (
            <div className="savebar">
              <span><b>{count("present")}</b> present, <b className={count("absent") ? "fail" : ""}>{count("absent")}</b> absent, <b>{count("late")}</b> late</span>
              {d.locked && <input aria-label="Reason for the correction" placeholder="Reason for the correction" value={reason} onChange={(e) => setReason(e.target.value)} />}
              <button className="main-button" disabled={busy} onClick={() => run(async () => {
                await api("attendance", "PUT", { section: section.id, date: get("date"), reason, rows: d.rows.map((r: Data) => ({ enrollment: r.enrollment, status: marks[r.enrollment], note: r.note })) });
                await register.reload();
                return "Attendance saved. Guardians of absent and late students are notified.";
              })}>Save attendance</button>
            </div>
          )}
        </>
      ))}
      {!day && section && (!totals.data ? <Loading error={totals.error} /> : (
        <div className="scroll"><table className="register">
          <thead><tr><th>No</th><th>{t("Name")}</th><th className="num">Days</th>{CODES.map(([k, v]) => <th key={k} className="num">{t(v)}</th>)}<th className="num">Attended</th></tr></thead>
          <tbody>{totals.data.map((r: Data, i: number) => <tr key={r.enrollment}><td>{i + 1}</td><td>{r.name}</td><td className="num">{r.days}</td>{CODES.map(([k]) => <td key={k} className="num">{r[k] ?? 0}</td>)}<td className={`num ${r.percent < 75 ? "fail" : ""}`}>{r.percent !== undefined ? `${r.percent}%` : "–"}</td></tr>)}</tbody>
        </table></div>
      ))}
    </>
  );
}
