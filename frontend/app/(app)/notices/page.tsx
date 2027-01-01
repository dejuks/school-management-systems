"use client";

import { AiWriter } from "@/components/ai";
import { useSession } from "@/components/session";
import { Head, Loading, Records } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const AUDIENCE = [{ id: "all", name: "Everyone" }, { id: "staff", name: "Staff only" }, { id: "families", name: "Parents and students" }];

export default function Notices() {
  const { t, has, date } = useSession();
  const editor = has("admin", "principal", "director", "registrar", "receptionist");
  const list = useApi(editor ? null : "notices"), grades = useApi(editor ? "grade-levels" : null);
  return (
    <>
      <Head title={t("Notice board")} />
      {editor ? <Records path="notices" assist={(v, set) => <AiWriter form="notice" current={v.text ?? ""} onUse={(text, title) => set({ ...v, text, ...(title ? { title } : {}) })} />} title="Notices" singular="notice" help="A new notice also goes to each person's Notifications."
        fields={[{ key: "title", label: "Title" }, { key: "audience", label: "For", type: "select", value: "all", options: AUDIENCE }, { key: "grade_level", label: "Only families of grade", type: "select", optional: true, options: grades.data }, { key: "show_from", label: "Show from", type: "date", value: today(), help: "A notice with a later date appears on the board that day, without a notification." }, { key: "text", label: "Text", type: "textarea" }]}
        columns={[{ label: "Notice", show: (n) => <><b>{n.title}</b><div style={{ whiteSpace: "pre-line" }}>{n.text}</div></> }, { label: "For", show: (n) => <>{n.audience_label}{n.grade_name && `, ${n.grade_name}`}</> }, { label: "From", show: (n) => date(n.show_from) }, { label: "By", show: (n) => n.created_name }]} />
        : !list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">There are no notices.</div> : list.data.map((n: Data) => (
          <article className="sheet" key={n.id}><h2>{n.title}</h2><p style={{ whiteSpace: "pre-line" }}>{n.text}</p><span className="quiet">{date(n.show_from)}, {n.created_name}</span></article>
        ))}
    </>
  );
}
