"use client";

import { useSession } from "@/components/session";
import { Head, Records, Tag, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";
import { today, toEthiopian } from "@/lib/dates";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const iso = (d: Date) => d.toISOString().slice(0, 10);
const step = (month: string, by: number) => { const d = new Date(`${month}-01T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() + by); return iso(d).slice(0, 7); };
const TONE: Record<string, string> = { holiday: "absent", exam: "late", meeting: "", event: "active", deadline: "late" };

export default function Calendar() {
  const { t, has, date, school } = useSession();
  const { get, set } = useUrlState({ month: today().slice(0, 7) });
  const month = get("month");
  const first = new Date(`${month}-01T00:00:00Z`);
  const begin = new Date(first.getTime() - ((first.getUTCDay() + 6) % 7) * 86400000);
  const last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0));
  const weeks = Math.ceil(((last.getTime() - begin.getTime()) / 86400000 + 1) / 7);
  const days = Array.from({ length: weeks * 7 }, (_, i) => iso(new Date(begin.getTime() + i * 86400000)));
  const range = query({ from: days[0], to: days[days.length - 1] });
  const events = useApi(get("edit") ? null : `events${range}`);
  const canEdit = has("admin", "principal", "director");
  return (
    <>
      <Head title={t("Calendar")} />
      {!get("edit") && <>
        <div className="actions" style={{ marginBottom: "1rem" }}><button onClick={() => set({ month: step(month, -1) })}>Previous</button><h2 style={{ margin: 0, minWidth: "9rem", textAlign: "center" }}>{first.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })}</h2><button onClick={() => set({ month: step(month, 1) })}>Next</button><button onClick={() => set({ month: null })}>This month</button></div>
        <div className="scroll"><table className="week"><thead><tr>{DAYS.map((d) => <th key={d}>{d}</th>)}</tr></thead><tbody>{Array.from({ length: weeks }, (_, w) => <tr key={w}>{days.slice(w * 7, w * 7 + 7).map((d) => (
          <td key={d} style={{ minWidth: "6.5rem", opacity: d.startsWith(month) ? 1 : 0.45, boxShadow: d === today() ? "inset 0 0 0 2px var(--ink)" : undefined }}>
            <b style={{ display: "inline" }}>{Number(d.slice(8))}</b>{school.calendar !== "gregorian" && <span className="quiet" style={{ fontSize: "0.85rem", float: "right" }}>{toEthiopian(d)[2]}</span>}
            {(events.data ?? []).filter((e: Data) => e.start <= d && d <= e.end).map((e: Data) => <div key={e.id} style={{ marginTop: "0.25rem" }}><span className={`tag ${{ absent: "bad", late: "warn", active: "good" }[TONE[e.kind]] ?? ""}`} style={{ whiteSpace: "normal" }}>{e.title}</span></div>)}
          </td>))}</tr>)}</tbody></table></div>
        {school.calendar !== "gregorian" && <p className="quiet">The small number is the Ethiopian day.</p>}
      </>}
      <Records key={month} path="events" params={range} title="Events" singular="event" editable={canEdit} onSaved={events.reload}
        fields={[{ key: "title", label: "Title" }, { key: "kind", label: "Type", type: "select", value: "event", options: [["holiday", "Holiday"], ["event", "Event"], ["exam", "Exam"], ["meeting", "Meeting"], ["deadline", "Deadline"]].map(([id, name]) => ({ id, name })) }, { key: "start", label: "First day", type: "date", value: today() }, { key: "end", label: "Last day", type: "date", value: today() }, { key: "audience", label: "For", type: "select", value: "all", options: [{ id: "all", name: "Everyone" }, { id: "staff", name: "Staff only" }, { id: "families", name: "Parents and students" }] }, { key: "note", label: "Note", optional: true }]}
        columns={[{ label: "Date", show: (e) => (e.start === e.end ? date(e.start) : `${date(e.start)} to ${date(e.end)}`) }, { label: "Event", show: (e) => <><b>{e.title}</b><div className="quiet">{e.note}</div></> }, { label: "Type", show: (e) => <Tag state={TONE[e.kind] || "x"}>{e.kind_label}</Tag> }, { label: "For", show: (e) => e.audience_label }]} />
    </>
  );
}
