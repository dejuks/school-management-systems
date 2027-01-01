"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Records, Select, StudentSearch, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, birr, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

function Loans() {
  const { has, date } = useSession();
  const { get, set } = useUrlState({ state: has("librarian", "principal", "admin", "auditor") ? "out" : "" });
  const list = useApi(`loans${query({ state: get("state") })}`);
  const { busy, run, note } = useAction();
  const desk = has("librarian");
  const act = (r: Data, step: string, text: (x: Data) => string) => run(async () => { const x = await api(`loans/${r.id}/${step}`, "POST", {}); await list.reload(); return text(x); });
  return (
    <>
      {note}
      <div className="filters"><Field label="Show"><Select value={get("state")} onChange={(v) => set({ state: v || "all" })} options={[{ id: "out", name: "On loan" }, { id: "overdue", name: "Overdue" }, { id: "fines", name: "Fines to pay" }, { id: "all", name: "All" }]} /></Field></div>
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">No books here.</div> : <div className="scroll"><table><thead><tr><th>Book</th><th>Borrower</th><th>Issued</th><th>Return before</th><th>Status</th>{desk && <th aria-label="Actions" />}</tr></thead>
        <tbody>{list.data.map((r: Data) => <tr key={r.id}><td><b>{r.book_title}</b></td><td>{r.borrower}<div className="quiet">{r.borrower_no ?? "Staff"}</div></td><td>{date(r.issued_on)}</td><td>{date(r.due_on)}</td>
          <td>{r.returned_on ? `Returned ${date(r.returned_on)}` : r.overdue ? <Tag state="overdue">{r.overdue} days late</Tag> : <Tag state="active">On loan</Tag>}{Number(r.fine) > 0 && <div>Fine {birr(r.fine)} Birr, {r.fine_paid ? "paid" : "not paid"}</div>}</td>
          {desk && <td className="actions">{!r.returned_on && <><button disabled={busy} onClick={() => act(r, "give_back", (x) => (Number(x.fine) > 0 ? `Returned ${x.overdue} days late. The fine is ${birr(x.fine)} Birr.` : "Returned."))}>Return</button><button disabled={busy} onClick={() => act(r, "renew", (x) => `Renewed until ${date(x.due_on)}.`)}>Renew</button></>}{Number(r.fine) > 0 && !r.fine_paid && <button disabled={busy} onClick={() => act(r, "fine_paid", () => "Fine marked as paid.")}>Fine paid</button>}</td>}</tr>)}</tbody></table></div>}
    </>
  );
}

function Issue() {
  const { school, date } = useSession();
  const books = useApi("books"), staff = useApi("lookup/staff");
  const later = new Date(Date.parse(today()) + school.library_days * 86400000).toISOString().slice(0, 10);
  const [form, setForm] = useState<Data>({ book: "", staff: "", due_on: later });
  const [student, setStudent] = useState<Data>(null);
  const [who, setWho] = useState("student");
  const { busy, run, note } = useAction();
  return (
    <div className="sheet"><h2>Issue a book</h2>{note}
      <Tabs items={[["student", "To a student"], ["staff", "To a staff member"]]} value={who} onPick={setWho} />
      {who === "student" && !student && <StudentSearch onPick={setStudent} />}
      {who === "student" && student && <p><b>{student.name}</b>, {student.student_no}, {student.class} <button type="button" className="plain" onClick={() => setStudent(null)}>Choose another</button></p>}
      <form onSubmit={(e) => { e.preventDefault(); run(async () => {
        if (who === "student" && !student) throw new Error("Choose the student first.");
        const x = await api("loans", "POST", { book: form.book, due_on: form.due_on, student: who === "student" ? student.id : null, staff: who === "staff" ? form.staff : null });
        setForm({ ...form, book: "" }); await books.reload(); return `${x.book_title} is issued to ${x.borrower} until ${date(x.due_on)}.`;
      }); }}>
        <div className="form" style={{ marginTop: "1rem" }}>
          {who === "staff" && <Field label="Staff member"><Select required value={form.staff} empty="Choose" onChange={(v) => setForm({ ...form, staff: v })} options={staff.data ?? []} /></Field>}
          <Field label="Book"><Select required value={form.book} empty="Choose" onChange={(v) => setForm({ ...form, book: v })} options={(books.data ?? []).filter((b: Data) => b.copies > b.out).map((b: Data) => ({ id: b.id, name: `${b.title} (${b.copies - b.out} left)` }))} /></Field>
          <Field label="Return before"><input type="date" required min={today()} value={form.due_on} onChange={(e) => setForm({ ...form, due_on: e.target.value })} /></Field>
        </div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Issue book</button>
      </form></div>
  );
}

export default function Library() {
  const { t, has } = useSession();
  const { get, set } = useUrlState({ tab: "books" });
  const subjects = useApi(has("librarian") ? "subjects" : null);
  const tab = get("tab"), all = has("librarian", "principal", "admin", "auditor");
  return (
    <>
      <Head title={t("Library")} />
      <Tabs items={[["books", "Books"], ["loans", all ? "Loans" : "My books"], ...(has("librarian") ? [["issue", "Issue a book"]] : [])]} value={tab} onPick={(k) => set({ tab: k, edit: null, state: null, q: null })} />
      {tab === "books" && <>
        {!get("edit") && <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")) }); }}><Field label="Title, author, subject or ISBN"><input name="q" defaultValue={get("q")} /></Field><button>{t("Search")}</button></form>}
        <Records path="books" params={query({ q: get("q") })} title="Books" singular="book" editable={has("librarian")}
          fields={[{ key: "title", label: "Title" }, { key: "author", label: "Author", optional: true }, { key: "subject", label: "Subject", type: "select", optional: true, options: subjects.data }, { key: "language", label: "Language", optional: true }, { key: "isbn", label: "ISBN", optional: true }, { key: "publisher", label: "Publisher", optional: true }, { key: "shelf", label: "Shelf", optional: true }, { key: "copies", label: "Copies", type: "number", step: "1", value: 1 }, { key: "price", label: "Price (Birr)", type: "number", optional: true }]}
          columns={[{ label: "Title", show: (b) => <><b>{b.title}</b><div className="quiet">{b.author}</div></> }, { label: "Subject", show: (b) => b.subject_name }, { label: "Language", show: (b) => b.language }, { label: "Shelf", show: (b) => b.shelf }, { label: "Copies", num: true, show: (b) => b.copies }, { label: "Available", num: true, show: (b) => <span className={b.copies - b.out <= 0 ? "fail" : ""}>{b.copies - b.out}</span> }]} /></>}
      {tab === "loans" && <Loans />}
      {tab === "issue" && has("librarian") && <Issue />}
    </>
  );
}
