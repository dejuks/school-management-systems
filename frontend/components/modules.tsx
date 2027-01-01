"use client";

import Link from "next/link";
import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import { api, birr, num, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";
import { useSession } from "./session";
import { AiWriter } from "./ai";
import { Field, Loading, Records, Select, StudentSearch, Tag, useAction, useUrlState, type FieldSpec } from "./ui";

type Spec = FieldSpec & { from?: string; fromLabel?: string };
type Col = [label: string, show: string | ((r: Data, date: (iso?: string | null) => string) => ReactNode), num?: boolean];
type List = { path: string; params?: string; title: string; singular: string; fields: Spec[]; columns: Col[]; write: string[]; help?: string; split?: boolean; change?: boolean; remove?: boolean };
type Tab = { key: string; label: string; roles?: string[]; list?: List; render?: ComponentType };
type Config = { title: string; note?: string; tabs: Tab[] };

const OPS = ["admin", "principal", "registrar"], SEE = [...OPS, "director", "auditor"], STOCK = ["admin", "principal", "accountant"], HR = ["admin", "principal"];
const pick = (...rows: [string, string][]) => rows.map(([id, name]) => ({ id, name }));
const person: Col = ["Student", (r) => <><b>{r.student_name}</b><div className="quiet">{r.student_no}, {r.class}</div></>];

function Stays() {
  const { has, date } = useSession();
  const rooms = useApi("rooms");
  const [version, setVersion] = useState(0);
  const { busy, run, note } = useAction();
  const edit = has(...OPS);
  return <>{note}<Records path="stays" version={version} title="Students in rooms" singular="student to a room" editable={edit} change={false} remove={false} onSaved={rooms.reload}
    fields={[{ key: "student", label: "Student", type: "student" }, { key: "room", label: "Room", type: "select", options: rooms.data?.filter((r: Data) => r.used < r.beds).map((r: Data) => ({ id: r.id, name: `${r.hostel_name}, ${r.number} (${r.beds - r.used} free)` })) }, { key: "start", label: "From", type: "date", value: today() }]}
    columns={[{ label: "Student", show: (r) => <><b>{r.student_name}</b><div className="quiet">{r.student_no}, {r.class}</div></> }, { label: "Room", show: (r) => r.room_name }, { label: "From", show: (r) => date(r.start) }, ...(edit ? [{ label: "End", show: (r: Data) => <button className="small-button" disabled={busy} onClick={() => confirm(`End the stay of ${r.student_name}?`) && run(async () => { await api(`stays/${r.id}/leave`, "POST", {}); await rooms.reload(); setVersion((v) => v + 1); return "The bed is free again."; })}>End stay</button> }] : [])]} /></>;
}

function GivenOut() {
  const { has, date } = useSession();
  const items = useApi("items"), stores = useApi("stores"), staff = useApi("lookup/staff");
  const [version, setVersion] = useState(0);
  const { busy, run, note } = useAction();
  return <>{note}<Records path="stock-out" version={version} title="Items given out" singular="item to a person" editable={has(...STOCK)} change={false} remove={false} onSaved={items.reload}
    fields={[{ key: "item", label: "Item", type: "select", options: items.data?.map((i: Data) => ({ id: i.id, name: `${i.name} (${i.stock} ${i.unit})` })) }, { key: "store", label: "From store", type: "select", options: stores.data }, { key: "staff", label: "Given to", type: "select", options: staff.data }, { key: "quantity", label: "Quantity", type: "number", step: "1", value: 1 }, { key: "date", label: "Date", type: "date", value: today() }, { key: "return_by", label: "Return before", type: "date", optional: true, help: "Leave empty for things that are used up." }]}
    columns={[{ label: "Item", show: (r) => <b>{r.item_name}</b> }, { label: "Quantity", num: true, show: (r) => r.quantity }, { label: "Given to", show: (r) => r.staff_name }, { label: "Date", show: (r) => date(r.date) }, { label: "Return", show: (r) => (r.returned_on ? `Returned ${date(r.returned_on)}` : r.return_by ? <>{date(r.return_by)} <button className="small-button" disabled={busy} onClick={() => run(async () => { await api(`stock-out/${r.id}/give_back`, "POST", {}); setVersion((v) => v + 1); return "Returned to the store."; })}>Returned</button></> : "Used up") }]} /></>;
}

function Points() {
  const list = useApi("behaviour-totals");
  if (!list.data) return <Loading error={list.error} />;
  return <section className="panel"><h2>Behaviour points</h2><div className="scroll"><table><thead><tr><th>Student</th><th className="num">Records</th><th className="num">Points</th></tr></thead><tbody>{list.data.map((r: Data) => <tr key={r.id}><td>{r.name}<div className="quiet">{r.student_no}</div></td><td className="num">{r.records}</td><td className={`num ${r.points < 0 ? "fail" : ""}`}><b>{r.points}</b></td></tr>)}</tbody></table></div>{!list.data.length && <p>No records yet.</p>}</section>;
}

/** Class picker for teachers (own classes) and the office (all). */
export function useClasses() {
  const { user, has, years } = useSession();
  const year = years.find((y) => y.status === "active");
  const all = has("principal", "director", "admin", "registrar", "auditor");
  const list = useApi(year ? `assignments${query({ year: year.id, teacher: all ? "" : user.id })}` : null);
  return { data: list.data as Data[] | null, options: list.data?.map((a: Data) => ({ id: a.id, name: `${a.section_label}: ${a.subject_name}` })) };
}

function Topics() {
  const { has, date, user } = useSession();
  const { get, set } = useUrlState();
  const classes = useClasses();
  const [version, setVersion] = useState(0), [source, setSource] = useState("");
  const { busy, run, note } = useAction();
  const chosen = classes.data?.find((a) => String(a.id) === get("class")) ?? classes.data?.[0];
  if (!classes.data) return <Loading />;
  if (!chosen) return <div className="panel">You have no classes in this year.</div>;
  const edit = has("principal", "director") || chosen.teacher === user.id;
  return (
    <>
      <div className="filters"><Field label="Class"><Select value={chosen.id} onChange={(v) => set({ class: v, edit: null })} options={classes.options ?? []} /></Field>
        {edit && <><Field label="Copy the topics of"><Select value={source} empty="Choose a class" onChange={setSource} options={(classes.options ?? []).filter((c: Data) => c.id !== chosen.id)} /></Field>
          <button disabled={busy || !source} onClick={() => run(async () => { const r = await api("topics/copy", "POST", { source, target: chosen.id }); setVersion((v) => v + 1); return `${r.copied} topics copied.`; })}>Copy</button></>}</div>
      {note}
      <Records key={chosen.id} path="topics" params={`?assignment=${chosen.id}`} version={version} title={`${chosen.subject_name}, ${chosen.section_label}`} singular="topic" editable={edit} split prepare={() => ({ assignment: chosen.id })}
        fields={[{ key: "lesson", label: "Lesson", help: "For example Number systems" }, { key: "title", label: "Topic" }, { key: "planned_on", label: "Planned for", type: "date", optional: true }, { key: "taught_on", label: "Taught on", type: "date", optional: true, help: "Fill this in after the lesson." }, { key: "objectives", label: "Objectives", type: "textarea", optional: true }, { key: "activities", label: "Activities", type: "textarea", optional: true }]}
        columns={[{ label: "Lesson", show: (r) => r.lesson }, { label: "Topic", show: (r) => <><b>{r.title}</b>{r.objectives && <div className="quiet">{r.objectives}</div>}</> }, { label: "Planned", show: (r) => date(r.planned_on) }, { label: "Taught", show: (r) => (r.taught_on ? <Tag state="done">{date(r.taught_on)}</Tag> : "Not yet") }]} />
    </>
  );
}

function Progress() {
  const list = useApi("syllabus-status");
  if (!list.data) return <Loading error={list.error} />;
  return <section className="panel"><h2>Syllabus progress</h2><div className="scroll"><table><thead><tr><th>Section</th><th>Subject</th><th>Teacher</th><th>Taught</th></tr></thead><tbody>{list.data.map((r: Data) => <tr key={r.id}><td>{r.section}</td><td><Link href={`/lesson-plan?tab=topics&class=${r.id}`}>{r.subject}</Link></td><td>{r.teacher}</td><td style={{ minWidth: "11rem" }}>{r.topics ? <>{r.taught} of {r.topics} topics<div className="meter"><i style={{ width: `${(r.taught * 100) / r.topics}%` }} /></div></> : <span className="quiet">No topics yet</span>}</td></tr>)}</tbody></table></div></section>;
}

function IssueCertificate() {
  const { date } = useSession();
  const templates = useApi("certificate-templates"), list = useApi("certificates");
  const [student, setStudent] = useState<Data>(null), [template, setTemplate] = useState("");
  const { busy, run, note } = useAction();
  return (
    <div className="split">
      <form className="panel" onSubmit={(e) => { e.preventDefault(); run(async () => { if (!student) throw new Error("Choose the student first."); const c = await api("certificates", "POST", { student: student.id, template }); setStudent(null); await list.reload(); return `${c.number} is ready. Open it from the list.`; }); }}>
        <h2>Issue a certificate</h2>{note}
        <div className="form">{student ? <div className="field"><span>Student</span><div>{student.name}, {student.class} <button type="button" className="plain" onClick={() => setStudent(null)}>Change</button></div></div> : <StudentSearch onPick={setStudent} />}
          <Field label="Certificate"><Select required value={template} empty="Choose" onChange={setTemplate} options={templates.data ?? []} /></Field></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Make certificate</button></form>
      <section className="panel"><h2>Issued certificates</h2>{!list.data ? <Loading error={list.error} /> : <div className="scroll"><table><thead><tr><th>Number</th><th>Student</th><th>Certificate</th><th>Date</th></tr></thead><tbody>{list.data.map((c: Data) => <tr key={c.id}><td><a href={`/api/certificates/${c.id}/pdf`} target="_blank">{c.number}</a></td><td>{c.student_name}<div className="quiet">{c.student_no}</div></td><td>{c.template_name}</td><td>{date(c.issued_on)}</td></tr>)}</tbody></table></div>}{list.data?.length === 0 && <p>None issued yet.</p>}</section>
    </div>
  );
}

function PrintBy({ kind }: { kind: "cards" | "admit" }) {
  const { years } = useSession();
  const year = years.find((y) => y.status === "active");
  const sections = useApi(year ? `sections?year=${year.id}` : null);
  const [section, setSection] = useState(""), [term, setTerm] = useState("");
  const { busy, run, note } = useAction();
  const open = (path: string) => run(async () => {
    const answer = await fetch(`/api/${path}`);
    if (!answer.ok) throw new Error((await answer.json()).detail);
    window.open(URL.createObjectURL(await answer.blob()));
  });
  const choices = (sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }));
  return (
    <div className="columns">
      <section className="panel"><h2>{kind === "cards" ? "Student ID cards" : "Exam admit cards"}</h2>{note}
        <p>{kind === "cards" ? "Ten cards on an A4 page, each with a QR code for the gate. A photo prints when it is in the student's documents." : "One page for each student with the dates, times and rooms from the exam timetable."}</p>
        <div className="filters"><Field label="Section"><Select value={section} empty="Choose" onChange={setSection} options={choices} /></Field>{kind === "admit" && <Field label="Term"><Select value={term} empty="Choose" onChange={setTerm} options={year?.terms ?? []} /></Field>}
          <button className="main-button" disabled={busy || !section || (kind === "admit" && !term)} onClick={() => open(kind === "cards" ? `id-cards?section=${section}` : `admit-cards?section=${section}&term=${term}`)}>Open PDF</button></div></section>
      {kind === "cards" && <section className="panel"><h2>Staff ID cards</h2><p>Cards for every active staff member.</p><button className="main-button" disabled={busy} onClick={() => open("id-cards?staff=1")}>Open PDF</button></section>}
    </div>
  );
}

function Posts() {
  const { date } = useSession();
  const list = useApi("web-posts");
  const { busy, run, note } = useAction();
  const [words, setWords] = useState({ title: "", text: "" });
  return (
    <div className="split">
      <form className="panel" onSubmit={(e) => { e.preventDefault(); const form = e.currentTarget, body = new FormData(form); if (!(body.get("image") as File)?.size) body.delete("image"); run(async () => { await api("web-posts", "POST", body); form.reset(); setWords({ title: "", text: "" }); await list.reload(); return "Published on the website."; }); }}>
        <h2>Add to the website</h2>{note}
        <AiWriter form="web" current={words.text} onUse={(text, title) => setWords({ title: title || words.title, text })} />
        <div className="form">
          <Field label="Type"><select name="kind"><option value="news">News</option><option value="event">Event</option><option value="gallery">Gallery picture</option></select></Field>
          <Field label="Title"><input name="title" required maxLength={160} value={words.title} onChange={(e) => setWords({ ...words, title: e.target.value })} /></Field><Field label="Date" help="Appears on the website from this day."><input name="date" type="date" required defaultValue={today()} /></Field>
          <Field label="Text (optional)"><textarea name="text" value={words.text} onChange={(e) => setWords({ ...words, text: e.target.value })} /></Field><Field label="Picture" help="JPG or PNG, up to 5 MB"><input name="image" type="file" accept=".jpg,.jpeg,.png" /></Field></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Publish</button></form>
      <section className="panel"><h2>News and pictures</h2>{!list.data ? <Loading error={list.error} /> : <div className="scroll"><table><thead><tr><th>Title</th><th>Type</th><th>Date</th><th /></tr></thead><tbody>{list.data.map((p: Data) => <tr key={p.id}><td><b>{p.title}</b>{p.has_image && <> <a href={`/api/public/image/${p.id}`} target="_blank">Picture</a></>}</td><td>{p.kind_label}</td><td>{date(p.date)}</td><td><button className="small-button danger" disabled={busy} onClick={() => confirm(`Delete ${p.title}?`) && run(async () => { await api(`web-posts/${p.id}`, "DELETE"); await list.reload(); return "Deleted."; })}>Delete</button></td></tr>)}</tbody></table></div>}</section>
    </div>
  );
}

function LiveClasses() {
  const { has, user } = useSession();
  const edit = has("teacher", "director", "principal", "admin");
  const classes = useClasses();
  const [now, setNow] = useState(0);
  useEffect(() => setNow(Date.now()), []);
  const when = (r: Data) => new Date(r.starts).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Addis_Ababa" });
  return <Records path="live-classes" title="Live classes and meetings" singular="live class" editable={edit} help="Create the meeting in Zoom or Google Meet, then paste its link here. Families of the class are notified."
    fields={[{ key: "title", label: "Title" }, { key: "assignment", label: "Class", type: "select", optional: true, options: classes.options ?? [], help: "Without a class it is a staff meeting." }, { key: "starts", label: "Starts", type: "datetime-local" }, { key: "minutes", label: "Minutes", type: "number", step: "1", value: 40 }, { key: "link", label: "Link", type: "url", help: "https://meet.google.com/… or https://zoom.us/…" }]}
    columns={[{ label: "Class", show: (r) => <><b>{r.title}</b><div className="quiet">{r.assignment_name ?? "Staff meeting"}</div></> }, { label: "Starts", show: when }, { label: "Minutes", num: true, show: (r) => r.minutes }, { label: "By", show: (r) => (r.created_by === user.id ? "You" : r.created_by_name) }, { label: "Join", show: (r) => (now > new Date(r.starts).getTime() + r.minutes * 60000 ? "Finished" : <a className="button small-button" href={r.link} target="_blank" rel="noreferrer">Join</a>) }]} />;
}

export const MODULES: Record<string, Config> = {
  transport: { title: "Transport", tabs: [
    { key: "riders", label: "Students on buses", list: { path: "riders", title: "Students on buses", singular: "student to a bus", write: OPS, fields: [{ key: "student", label: "Student", type: "student" }, { key: "stop", label: "Stop", type: "select", from: "stops", fromLabel: "full_name" }], columns: [person, ["Route and stop", "stop_name"]] } },
    { key: "routes", label: "Routes", roles: SEE, list: { path: "routes", title: "Routes", singular: "route", write: OPS, help: "To collect the fare, make a fee plan for chosen students.", fields: [{ key: "name", label: "Route" }, { key: "vehicle", label: "Vehicle", type: "select", optional: true, from: "vehicles", fromLabel: "plate" }, { key: "fare", label: "Fare per month (Birr)", type: "number", value: 0 }], columns: [["Route", (r) => <b>{r.name}</b>], ["Vehicle", "vehicle_name"], ["Fare", (r) => birr(r.fare), true]] } },
    { key: "stops", label: "Stops", roles: SEE, list: { path: "stops", title: "Stops", singular: "stop", write: OPS, fields: [{ key: "route", label: "Route", type: "select", from: "routes" }, { key: "name", label: "Stop" }, { key: "pickup", label: "Morning time", type: "time" }, { key: "drop", label: "Afternoon time", type: "time" }], columns: [["Route", "route_name"], ["Stop", (r) => <b>{r.name}</b>], ["Morning", (r) => r.pickup.slice(0, 5)], ["Afternoon", (r) => r.drop.slice(0, 5)]] } },
    { key: "vehicles", label: "Vehicles", roles: SEE, list: { path: "vehicles", title: "Vehicles", singular: "vehicle", write: OPS, fields: [{ key: "plate", label: "Plate number" }, { key: "model", label: "Model", optional: true }, { key: "seats", label: "Seats", type: "number", step: "1", value: 30 }, { key: "driver", label: "Driver" }, { key: "driver_phone", label: "Driver's phone", optional: true }, { key: "licence", label: "Driving licence", optional: true }, { key: "inspection_until", label: "Inspection valid until", type: "date", optional: true }, { key: "insurance_until", label: "Insurance valid until", type: "date", optional: true }],
      columns: [["Plate", (r) => <><b>{r.plate}</b><div className="quiet">{r.model}</div></>], ["Seats", "seats", true], ["Driver", (r) => <>{r.driver}<div className="quiet">{r.driver_phone}</div></>], ["Inspection until", (r, d) => <span className={r.inspection_until && r.inspection_until < today() ? "fail" : ""}>{d(r.inspection_until)}</span>], ["Insurance until", (r, d) => <span className={r.insurance_until && r.insurance_until < today() ? "fail" : ""}>{d(r.insurance_until)}</span>]] } },
  ] },
  hostel: { title: "Hostel", tabs: [
    { key: "stays", label: "Students in rooms", render: Stays },
    { key: "rooms", label: "Rooms", list: { path: "rooms", title: "Rooms", singular: "room", write: OPS, fields: [{ key: "hostel", label: "Hostel", type: "select", from: "hostels" }, { key: "number", label: "Room number" }, { key: "type", label: "Type", optional: true }, { key: "beds", label: "Beds", type: "number", step: "1", value: 4 }, { key: "cost", label: "Cost per bed (Birr)", type: "number", value: 0 }], columns: [["Hostel", "hostel_name"], ["Room", (r) => <b>{r.number}</b>], ["Type", "type"], ["Beds used", (r) => `${r.used} of ${r.beds}`, true], ["Cost", (r) => birr(r.cost), true]] } },
    { key: "hostels", label: "Hostels", list: { path: "hostels", title: "Hostels", singular: "hostel", write: OPS, fields: [{ key: "name", label: "Name" }, { key: "kind", label: "For", type: "select", value: "girls", options: pick(["girls", "Girls"], ["boys", "Boys"], ["mixed", "Mixed"]) }, { key: "warden", label: "Warden", optional: true }, { key: "address", label: "Address", optional: true }], columns: [["Hostel", (r) => <b>{r.name}</b>], ["For", "kind_label"], ["Warden", "warden"], ["Address", "address"]] } },
  ] },
  inventory: { title: "Inventory", tabs: [
    { key: "items", label: "Items", list: { path: "items", title: "Items", singular: "item", write: STOCK, fields: [{ key: "name", label: "Item" }, { key: "category", label: "Category", type: "select", from: "item-categories" }, { key: "unit", label: "Unit", value: "piece" }, { key: "low_level", label: "Warn when the stock falls to", type: "number", step: "1", value: 0 }], columns: [["Item", (r) => <b>{r.name}</b>], ["Category", "category_name"], ["In stock", (r) => <span className={r.stock <= r.low_level ? "fail" : ""}>{r.stock} {r.unit}</span>, true], ["Warning level", "low_level", true]] } },
    { key: "in", label: "Stock received", list: { path: "stock-in", title: "Stock received", singular: "stock", write: STOCK, change: false, fields: [{ key: "item", label: "Item", type: "select", from: "items" }, { key: "store", label: "Store", type: "select", from: "stores" }, { key: "supplier", label: "Supplier", type: "select", optional: true, from: "suppliers" }, { key: "quantity", label: "Quantity", type: "number", step: "1" }, { key: "price", label: "Price of one (Birr)", type: "number", value: 0 }, { key: "date", label: "Date", type: "date", value: today() }], columns: [["Date", (r, d) => d(r.date)], ["Item", (r) => <b>{r.item_name}</b>], ["Store", "store_name"], ["Supplier", "supplier_name"], ["Quantity", "quantity", true], ["Cost", (r) => birr(r.quantity * r.price), true]] } },
    { key: "out", label: "Items given out", render: GivenOut },
    { key: "categories", label: "Categories", list: { path: "item-categories", title: "Item categories", singular: "category", write: STOCK, fields: [{ key: "name", label: "Name" }], columns: [["Category", "name"]] } },
    { key: "stores", label: "Stores", list: { path: "stores", title: "Stores", singular: "store", write: STOCK, fields: [{ key: "name", label: "Name" }, { key: "keeper", label: "Store keeper", optional: true }], columns: [["Store", "name"], ["Store keeper", "keeper"]] } },
    { key: "suppliers", label: "Suppliers", list: { path: "suppliers", title: "Suppliers", singular: "supplier", write: STOCK, fields: [{ key: "name", label: "Name" }, { key: "phone", label: "Phone", optional: true }, { key: "address", label: "Address", optional: true }], columns: [["Supplier", "name"], ["Phone", "phone"], ["Address", "address"]] } },
  ] },
  behaviour: { title: "Behaviour", tabs: [
    { key: "incidents", label: "Records", list: { path: "incidents", title: "Behaviour records", singular: "record", write: ["teacher", "director", "principal"], change: false, help: "The parents are notified and can read the record.", fields: [{ key: "student", label: "Student", type: "student" }, { key: "type", label: "What happened", type: "select", from: "incident-types" }, { key: "date", label: "Date", type: "date", value: today() }, { key: "note", label: "Details", optional: true }, { key: "action", label: "What the school did", optional: true }], columns: [["Date", (r, d) => d(r.date)], person, ["Record", (r) => <><b>{r.type_name}</b><div>{r.note}</div></>], ["What the school did", "action"], ["By", "recorded_by_name"]] } },
    { key: "points", label: "Points", roles: [...SEE, "teacher"], render: Points },
    { key: "types", label: "Types", roles: ["admin", "principal", "director"], list: { path: "incident-types", title: "Types of records", singular: "type", write: ["admin", "principal", "director"], fields: [{ key: "name", label: "Name" }, { key: "points", label: "Points", type: "number", step: "1", value: 0, help: "Use a minus for bad behaviour, for example -5." }], columns: [["Type", "name"], ["Points", "points", true]] } },
  ] },
  "staff-setup": { title: "Staff setup", tabs: [
    { key: "departments", label: "Departments", list: { path: "departments", title: "Departments", singular: "department", write: HR, fields: [{ key: "name", label: "Name" }], columns: [["Department", "name"]] } },
    { key: "designations", label: "Positions", list: { path: "designations", title: "Positions", singular: "position", write: HR, fields: [{ key: "name", label: "Name", help: "For example Head teacher" }], columns: [["Position", "name"]] } },
    { key: "leave", label: "Leave types", list: { path: "leave-types", title: "Leave types", singular: "leave type", write: HR, fields: [{ key: "name", label: "Name" }, { key: "days_per_year", label: "Days per year", type: "number", step: "1", value: 0, help: "0 means no limit." }], columns: [["Leave", "name"], ["Days per year", (r) => r.days_per_year || "No limit", true]] } },
    { key: "tax", label: "Income tax", roles: HR, list: { path: "tax-bands", title: "Monthly income tax", singular: "tax band", write: [...HR, "accountant"], help: "Filled in from Proclamation 1395/2025. Check it with your tax office, and change it when the law changes.", fields: [{ key: "above", label: "Income above (Birr)", type: "number" }, { key: "rate", label: "Tax rate (%)", type: "number" }], columns: [["Income above", (r) => birr(r.above), true], ["Rate", (r) => `${num(r.rate)}%`, true]] } },
  ] },
  alumni: { title: "Alumni", note: "Students appear here by themselves when they graduate.", tabs: [
    { key: "all", label: "Alumni", list: { path: "alumni", title: "Former students", singular: "former student", write: [], fields: [], columns: [person, ["Phone", "phone"], ["Email", "email"], ["Work", "occupation"], ["Address", "address"], ["Change", (r) => <EditAlumnus row={r} />]] } },
  ] },
  certificates: { title: "Certificates", tabs: [
    { key: "issue", label: "Issue certificates", roles: OPS, render: IssueCertificate },
    { key: "templates", label: "Certificate texts", roles: OPS, list: { path: "certificate-templates", title: "Certificate texts", singular: "certificate text", write: OPS, split: false, help: "Words in {brackets} are filled in for each student: {name} {student_no} {sex} {birth_date} {mother} {grade} {section} {year} {average} {decision} {status} {date} {school}", fields: [{ key: "name", label: "Name in the list" }, { key: "title", label: "Title on the certificate" }, { key: "text", label: "Text", type: "textarea", help: "Each new line starts a new line on the certificate." }, { key: "signature_left", label: "Left signature", value: "Registrar" }, { key: "signature_right", label: "Right signature", value: "Principal" }], columns: [["Name", (r) => <b>{r.name}</b>], ["Title", "title"], ["Text", (r) => r.text.slice(0, 140) + "…"]] } },
    { key: "cards", label: "ID cards", roles: OPS, render: () => <PrintBy kind="cards" /> },
    { key: "admit", label: "Admit cards", roles: [...OPS, "director"], render: () => <PrintBy kind="admit" /> },
  ] },
  website: { title: "Website", note: "What you write here is public when the website is on.", tabs: [
    { key: "pages", label: "Pages", list: { path: "web-pages", title: "Pages", singular: "page", write: HR, split: false, fields: [{ key: "title", label: "Title" }, { key: "slug", label: "Address", help: "Small letters, numbers and -. For example about" }, { key: "order", label: "Order in the menu", type: "number", step: "1", value: 1 }, { key: "text", label: "Text", type: "textarea", help: "An empty line starts a new paragraph." }, { key: "in_menu", label: "Show in the menu", type: "checkbox", value: true }, { key: "published", label: "Published", type: "checkbox", value: true }], columns: [["Title", (r) => <b>{r.title}</b>], ["Address", (r) => <SiteLink slug={r.slug} />], ["Order", "order", true], ["Status", (r) => <Tag state={r.published ? "published" : "draft"} />]] } },
    { key: "posts", label: "News and pictures", render: Posts },
  ] },
  "lesson-plan": { title: "Lesson plan", tabs: [{ key: "topics", label: "Lessons and topics", render: Topics }, { key: "status", label: "Syllabus progress", roles: [...SEE, "teacher"], render: Progress }] },
  "live-classes": { title: "Live classes", tabs: [{ key: "all", label: "Live classes", render: LiveClasses }] },
  tasks: { title: "To do", tabs: [{ key: "all", label: "To do", render: Todo }] },
};

function SiteLink({ slug }: { slug: string }) {
  const { school } = useSession();
  return <a href={`/site/${slug}?school=${school.code}`} target="_blank">/site/{slug}</a>;
}

function EditAlumnus({ row }: { row: Data }) {
  const [form, setForm] = useState<Data>(null);
  const [saved, setSaved] = useState(false);
  const { busy, run, note } = useAction();
  if (!form) return <button className="small-button" onClick={() => setForm(row)}>{saved ? "Saved" : "Change"}</button>;
  return <form className="form" style={{ minWidth: "14rem" }} onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`alumni/${row.id}`, "PATCH", { phone: form.phone, email: form.email, occupation: form.occupation, address: form.address }); setForm(null); setSaved(true); location.reload(); }); }}>{note}
    {["phone", "email", "occupation", "address"].map((k) => <Field key={k} label={k === "occupation" ? "Work" : k[0].toUpperCase() + k.slice(1)}><input type={k === "email" ? "email" : "text"} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></Field>)}<button className="main-button" disabled={busy}>Save</button></form>;
}

function Todo() {
  const { date } = useSession();
  const list = useApi("tasks");
  const [form, setForm] = useState({ title: "", due: "" });
  const { busy, run, note } = useAction();
  const act = (work: () => Promise<unknown>) => run(async () => { await work(); await list.reload(); });
  return (
    <div className="split">
      <form className="panel" onSubmit={(e) => { e.preventDefault(); act(async () => { await api("tasks", "POST", { ...form, due: form.due || null }); setForm({ title: "", due: "" }); }); }}><h2>Add a task</h2>{note}
        <div className="form"><Field label="Task"><input required maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field><Field label="Finish before (optional)"><input type="date" value={form.due} onChange={(e) => setForm({ ...form, due: e.target.value })} /></Field></div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Add task</button></form>
      <section className="panel"><h2>My tasks</h2>{!list.data ? <Loading error={list.error} /> : !list.data.length ? <p>Nothing to do.</p> : list.data.map((t: Data) => <div key={t.id} className="tools" style={{ margin: 0, borderBottom: "1px solid var(--rule)" }}><label className="check"><input type="checkbox" checked={t.done} disabled={busy} onChange={(e) => act(() => api(`tasks/${t.id}`, "PATCH", { done: e.target.checked }))} /><span style={t.done ? { textDecoration: "line-through", color: "var(--quiet)" } : undefined}>{t.title}</span></label>
        <span>{t.due && <span className={!t.done && t.due < today() ? "fail" : "quiet"}>{date(t.due)}</span>} <button className="plain" onClick={() => act(() => api(`tasks/${t.id}`, "DELETE"))}>Delete</button></span></div>)}</section>
    </div>
  );
}
