"use client";

import { useSession } from "@/components/session";
import { Field, Head, Records, Select, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

export default function Exams() {
  const { t, has, date, years } = useSession();
  const { get, set } = useUrlState();
  const canEdit = has("admin", "principal", "director");
  const year = years.find((y) => y.status === "active") ?? years[0];
  const assignments = useApi(canEdit && year ? `assignments?year=${year.id}` : null);
  const teachers = useApi(canEdit ? "teachers" : null);
  const sections = useApi(year ? `sections?year=${year.id}${has("admin", "principal", "director", "registrar", "auditor") ? "" : "&mine=1"}` : null);
  return (
    <>
      <Head title={t("Exam timetable")} note="The system refuses an exam when the section, room or invigilator is already busy." />
      {years.length > 0 && !get("edit") && <div className="filters"><Field label="Section"><Select value={get("section")} empty="All sections" onChange={(v) => set({ section: v })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field></div>}
      <Records path="exams" params={query({ section: get("section") })} title={year ? year.name : "Exams"} singular="exam" editable={canEdit}
        fields={[
          { key: "name", label: "Exam", value: "Final exam" },
          { key: "term", label: "Term", type: "select", options: year?.terms ?? [] },
          { key: "assignment", label: "Class and subject", type: "select", options: assignments.data?.map((a: Data) => ({ id: a.id, name: `${a.section_label}: ${a.subject_name}` })) },
          { key: "date", label: "Date", type: "date" }, { key: "start", label: "Starts", type: "time" }, { key: "end", label: "Ends", type: "time" },
          { key: "room", label: "Room", optional: true },
          { key: "invigilator", label: "Invigilator", type: "select", optional: true, options: teachers.data?.map((u: Data) => ({ id: u.user, name: u.name })) },
        ]}
        columns={[
          { label: "Date", show: (r) => date(r.date) }, { label: "Time", show: (r) => `${r.start.slice(0, 5)} to ${r.end.slice(0, 5)}` }, { label: "Section", show: (r) => r.section_label },
          { label: "Subject", show: (r) => r.subject_name }, { label: "Exam", show: (r) => r.name }, { label: "Room", show: (r) => r.room }, { label: "Invigilator", show: (r) => r.invigilator_name },
        ]} />
    </>
  );
}
