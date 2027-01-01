"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Head, Records, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { today } from "@/lib/dates";

const list = (rows: string[][]) => rows.map(([id, name]) => ({ id, name }));
const time = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Addis_Ababa" });

export default function FrontOffice() {
  const { t, has, date } = useSession();
  const { get, set } = useUrlState({ tab: "enquiries" });
  const grades = useApi("grade-levels");
  const { busy, run, note } = useAction();
  const [version, setVersion] = useState(0);
  const tab = get("tab"), editable = has("receptionist", "registrar", "principal", "admin");
  return (
    <>
      <Head title={t("Front office")} />
      <Tabs items={[["enquiries", "Enquiries"], ["visitors", "Visitors"], ["calls", "Phone calls"], ["post", "Letters"], ["complaints", "Complaints"]]} value={tab} onPick={(k) => set({ tab: k, edit: null })} />
      {note}
      {tab === "enquiries" && <Records path="enquiries" title="Admission enquiries" singular="enquiry" editable={editable}
        fields={[{ key: "name", label: "Name" }, { key: "phone", label: "Phone", help: "For example 0911234567" }, { key: "child", label: "Child's name", optional: true }, { key: "grade_level", label: "Grade", type: "select", optional: true, options: grades.data }, { key: "source", label: "How they came", type: "select", value: "visit", options: list([["visit", "Visit"], ["phone", "Phone"], ["family", "Another family"], ["online", "Online"], ["advert", "Advertisement"], ["other", "Other"]]) }, { key: "date", label: "Date", type: "date", value: today() }, { key: "follow_up", label: "Call again on", type: "date", optional: true }, { key: "status", label: "Status", type: "select", value: "open", options: list([["open", "Open"], ["applied", "Applied"], ["closed", "Closed"]]) }, { key: "note", label: "Note", type: "textarea", optional: true }]}
        columns={[{ label: "Name", show: (r) => <><b>{r.name}</b><div className="quiet">{r.phone}</div></> }, { label: "Child", show: (r) => [r.child, r.grade_name].filter(Boolean).join(", ") }, { label: "Date", show: (r) => date(r.date) }, { label: "Call again", show: (r) => (r.follow_up ? <span className={r.status === "open" && r.follow_up <= today() ? "fail" : ""}>{date(r.follow_up)}</span> : "") }, { label: "Note", show: (r) => r.note }, { label: "Status", show: (r) => <Tag state={r.status}>{r.status_label}</Tag> }]} />}
      {tab === "visitors" && <Records path="visitors" version={version} title="Visitors" singular="visitor" help="The last 90 days, and everyone who is still inside." editable={editable} remove={false}
        fields={[{ key: "name", label: "Name" }, { key: "phone", label: "Phone", optional: true }, { key: "purpose", label: "Purpose" }, { key: "host", label: "Came to see", optional: true }, { key: "badge", label: "Badge number", optional: true }, { key: "people", label: "People", type: "number", step: "1", value: 1 }]}
        columns={[{ label: "Name", show: (r) => <><b>{r.name}</b><div className="quiet">{r.phone}</div></> }, { label: "Purpose", show: (r) => r.purpose }, { label: "Came to see", show: (r) => r.host }, { label: "Badge", show: (r) => r.badge }, { label: "People", num: true, show: (r) => r.people }, { label: "Arrived", show: (r) => time(r.arrived) }, { label: "Left", show: (r) => (r.left ? time(r.left) : editable ? <button disabled={busy} onClick={() => run(async () => { await api(`visitors/${r.id}/leave`, "POST", {}); setVersion((v) => v + 1); })}>Check out</button> : "Inside") }]} />}
      {tab === "calls" && <Records path="calls" title="Phone calls" singular="call" editable={editable}
        fields={[{ key: "direction", label: "Call", type: "select", value: "incoming", options: list([["incoming", "Incoming"], ["outgoing", "Outgoing"]]) }, { key: "name", label: "Name" }, { key: "phone", label: "Phone" }, { key: "date", label: "Date", type: "date", value: today() }, { key: "subject", label: "About" }, { key: "follow_up", label: "Call again on", type: "date", optional: true }]}
        columns={[{ label: "Date", show: (r) => date(r.date) }, { label: "Call", show: (r) => r.direction_label }, { label: "Name", show: (r) => <><b>{r.name}</b><div className="quiet">{r.phone}</div></> }, { label: "About", show: (r) => r.subject }, { label: "Call again", show: (r) => date(r.follow_up) }]} />}
      {tab === "complaints" && <Records path="complaints" title="Complaints" singular="complaint" editable={editable} split={false}
        fields={[{ key: "name", label: "From" }, { key: "phone", label: "Phone", optional: true }, { key: "about", label: "About" }, { key: "date", label: "Date", type: "date", value: today() }, { key: "assigned_to", label: "Given to", optional: true }, { key: "status", label: "Status", type: "select", value: "open", options: list([["open", "Open"], ["solved", "Solved"]]) }, { key: "text", label: "Details", type: "textarea", optional: true }, { key: "action", label: "What was done", optional: true, wide: true }]}
        columns={[{ label: "Date", show: (r) => date(r.date) }, { label: "From", show: (r) => <><b>{r.name}</b><div className="quiet">{r.phone}</div></> }, { label: "About", show: (r) => r.about }, { label: "Given to", show: (r) => r.assigned_to }, { label: "What was done", show: (r) => r.action }, { label: "Status", show: (r) => <Tag state={r.status === "solved" ? "done" : "pending"}>{r.status_label}</Tag> }]} />}
      {tab === "post" && <Records path="post" title="Letters received and sent" singular="letter" editable={editable}
        fields={[{ key: "direction", label: "Letter", type: "select", value: "received", options: list([["received", "Received"], ["sent", "Sent"]]) }, { key: "title", label: "Subject" }, { key: "party", label: "From or to" }, { key: "reference", label: "Reference number", optional: true }, { key: "date", label: "Date", type: "date", value: today() }, { key: "note", label: "Note", optional: true }]}
        columns={[{ label: "Date", show: (r) => date(r.date) }, { label: "Letter", show: (r) => r.direction_label }, { label: "Subject", show: (r) => <b>{r.title}</b> }, { label: "From or to", show: (r) => r.party }, { label: "Reference", show: (r) => r.reference }]} />}
    </>
  );
}
