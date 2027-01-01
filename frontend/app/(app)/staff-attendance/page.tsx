"use client";

import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, useAction, useUrlState } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const CODES = [["present", "Present"], ["late", "Late"], ["half_day", "Half day"], ["absent", "Absent"], ["leave", "On leave"]];

export default function StaffAttendance() {
  const { date } = useSession();
  const { get, set } = useUrlState({ date: today() });
  const day = useApi(`staff-attendance?date=${get("date")}`);
  const [marks, setMarks] = useState<Record<number, string>>({});
  const { busy, run, note, setMessage } = useAction();
  const d = day.data;
  useEffect(() => { if (d) setMarks(Object.fromEntries(d.rows.map((r: Data) => [r.user, r.status ?? (r.leave ? "leave" : "present")]))); }, [d]);
  useEffect(() => setMessage(null), [get("date")]);
  return (
    <>
      <Head title="Staff attendance" note={date(get("date"))} />
      <div className="filters"><Field label="Date"><input type="date" max={today()} value={get("date")} onChange={(e) => set({ date: e.target.value })} /></Field></div>
      {note}
      {!d ? <Loading error={day.error} /> : <>
        {!d.submitted && d.can_edit && <div className="note">Not recorded yet. Everyone starts as present, and people with approved leave as on leave.</div>}
        <div className="scroll"><table className="register"><thead><tr><th>No</th><th>Name</th><th>Status</th></tr></thead><tbody>{d.rows.map((r: Data, i: number) => <tr key={r.user}><td>{i + 1}</td><td>{r.name}</td><td><div className="choices" role="group" aria-label={`Attendance of ${r.name}`}>{CODES.map(([k, v]) => <button key={k} type="button" className={k} disabled={!d.can_edit} aria-pressed={(d.submitted || d.can_edit) && marks[r.user] === k} onClick={() => setMarks({ ...marks, [r.user]: k })}>{v}</button>)}</div></td></tr>)}</tbody></table></div>
        {d.can_edit && <div className="savebar"><button className="main-button" disabled={busy} onClick={() => run(async () => { await api("staff-attendance", "PUT", { date: get("date"), rows: d.rows.map((r: Data) => ({ user: r.user, status: marks[r.user] })) }); await day.reload(); return "Saved."; })}>Save attendance</button></div>}</>}
    </>
  );
}
