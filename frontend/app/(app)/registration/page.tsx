"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Records, Tag, useUrlState } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const state = (p: Data) => (today() < p.opens ? "Opens later" : today() > p.closes ? "Finished" : "Open now");

export default function Registration() {
  const { has, years, date } = useSession();
  const { get, set } = useUrlState();
  const canEdit = has("admin", "principal", "director");
  const periods = useApi("registration-periods"), grades = useApi("grade-levels"), teachers = useApi("teachers");
  const open = years.filter((y) => y.status !== "closed");
  const period = get("period") && periods.data?.find((p: Data) => String(p.id) === get("period"));
  if (period) return (
    <>
      <Head title={`Teachers who register, ${period.name}`} back={["/registration", "registration periods"]} note={<>{period.year_name}, {date(period.opens)} to {date(period.closes)}. <Tag state={state(period) === "Open now" ? "open" : ""}>{state(period)}</Tag></>} />
      <Records key="duties" path="registration-duties" params={`?period=${period.id}`} title="Teachers and their grades" singular="teacher" editable={canEdit} split
        help="Each teacher can register students only for these grades, and only on the days of the period. Choose two or three grades for one teacher if you need to."
        prepare={() => ({ period: period.id })}
        fields={[
          { key: "teacher", label: "Teacher", type: "select", options: teachers.data?.filter((u: Data) => u.username).map((u: Data) => ({ id: u.user, name: u.name })), help: "Only teachers who have a login." },
          { key: "grades", label: "Grades", type: "multi", options: grades.data },
        ]}
        columns={[{ label: "Teacher", show: (r) => <b>{r.teacher_name}</b> }, { label: "Registers", show: (r) => r.grade_names.join(", ") }, { label: "Registered so far", num: true, show: (r) => r.registered }]} />
    </>
  );
  return (
    <>
      <Head title="Registration period" note="Teachers register students in this period. The registrar and the principal can register on any day. The system administrator does not register students." />
      <Records key="periods" path="registration-periods" title="Periods" singular="period" editable={canEdit} onSaved={periods.reload}
        fields={[{ key: "year", label: "Academic year", type: "select", options: open, value: (open.find((y) => y.status === "active") ?? open[0])?.id }, { key: "name", label: "Name", value: "Registration" }, { key: "opens", label: "First day", type: "date" }, { key: "closes", label: "Last day", type: "date" }]}
        columns={[{ label: "Period", show: (r) => <><b>{r.name}</b><div className="quiet">{r.year_name}</div></> }, { label: "Days", show: (r) => `${date(r.opens)} to ${date(r.closes)}` }, { label: "Now", show: (r) => <Tag state={state(r) === "Open now" ? "open" : ""}>{state(r)}</Tag> },
          { label: "Teachers", show: (r) => <button type="button" className="small-button" onClick={() => set({ period: String(r.id), edit: null })}>Teachers and grades</button> }]} />
      {canEdit && teachers.data && !teachers.data.some((u: Data) => u.username) && <div className="note warn" style={{ marginTop: "1.25rem" }}>No teacher has a login yet. <Link href="/teachers">Open the teacher list</Link> and create one first.</div>}
    </>
  );
}
