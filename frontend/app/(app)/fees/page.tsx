"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { METHODS } from "@/components/student-fees";
import { Field, Head, Loading, Pager, Records, Select, StudentSearch, Tabs, Tag, useAction, useUrlState } from "@/components/ui";
import { api, birr, num, query, useApi, words, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const TABS = [["collect", "Collect fees"], ["invoices", "Invoices"], ["receipts", "Receipts"], ["plans", "Fee plans"], ["discounts", "Discounts"], ["adjustments", "Adjustments"], ["names", "Fee names"]];

function Collect() {
  const router = useRouter();
  const open = useApi("invoices?state=overdue&page_size=15");
  return (
    <div className="columns">
      <section className="sheet"><h2>Find the student</h2><StudentSearch onPick={(s) => router.push(`/fees/student/${s.id}`)} /></section>
      <section className="sheet"><h2>Overdue</h2>
        {!open.data ? <Loading error={open.error} /> : !open.data.count ? <p>Nobody is overdue.</p> : <>
          <ul className="todo">{open.data.results.map((i: Data) => <li key={i.id}><Link href={`/fees/student/${i.student}`} style={{ justifyContent: "space-between" }}><span>{i.student_name} <span className="quiet">{i.section_label ?? i.grade_name}</span></span><b>{birr(i.balance)}</b></Link></li>)}</ul>
          {open.data.count > 15 && <p style={{ marginTop: "0.75rem" }}><Link href="/fees?tab=invoices&state=overdue">See all {open.data.count}</Link></p>}</>}
      </section>
    </div>
  );
}

function Invoices() {
  const { years, date, has } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const year = years.find((y) => y.status === "active") ?? years[0];
  const sections = useApi(year ? `sections?year=${year.id}` : null);
  const filters = { q: get("q"), state: get("state"), section: get("section") };
  const list = useApi(`invoices${query({ ...filters, page: get("page") })}`);
  const { busy, run, note } = useAction();
  return (
    <>
      <div className="head"><p className="quiet" style={{ margin: 0 }}>{list.data && `${list.data.count} invoices, ${birr(list.data.unpaid_total)} Birr unpaid`}</p>
        <div className="actions"><a className="button" href={`/api/invoices/export${query(filters)}`}>Download (CSV)</a>
          {has("accountant") && <button disabled={busy} onClick={() => confirm("Notify every family with overdue fees?") && run(async () => { const r = await api("invoices/remind", "POST", {}); return `${r.students} students are overdue. ${r.reached} families have an account and were notified.`; })}>Remind overdue families</button>}</div></div>
      {note}
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="Student or invoice number"><input name="q" defaultValue={get("q")} /></Field><button>Search</button>
        <Field label="Status"><Select value={get("state")} empty="All" onChange={(v) => set({ state: v, page: null })} options={[{ id: "open", name: "Not fully paid" }, { id: "overdue", name: "Overdue" }, { id: "paid", name: "Paid" }]} /></Field>
        <Field label="Section"><Select value={get("section")} empty="All sections" onChange={(v) => set({ section: v, page: null })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>
      </form>
      {!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="sheet">No invoices match. Invoices are made from a fee plan.</div> : (
        <div className="scroll"><table><thead><tr><th>Student</th><th>Class</th><th>For</th><th>Due</th><th className="pay">Paid</th><th className="pay">To pay</th><th>Status</th></tr></thead>
          <tbody>{list.data.results.map((i: Data) => <tr key={i.id}><td><Link href={`/fees/student/${i.student}`}>{i.student_name}</Link><div className="quiet">{i.number}</div></td><td>{i.section_label ?? i.grade_name}</td><td>{i.plan_name}</td><td>{date(i.due_date)}</td><td className="pay">{birr(i.paid)}</td><td className="pay"><b>{birr(i.balance)}</b></td><td><Tag state={i.state}>{words(i.state)}</Tag></td></tr>)}</tbody></table></div>
      )}
      {list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}

function Receipts() {
  const { date } = useSession();
  const { get, set } = useUrlState({ page: "1", from: today(), to: today() });
  const list = useApi(`payments${query({ q: get("q"), method: get("method"), from: get("from"), to: get("to"), page: get("page") })}`);
  return (
    <>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="From"><input type="date" value={get("from")} onChange={(e) => set({ from: e.target.value, page: null })} /></Field>
        <Field label="To"><input type="date" value={get("to")} onChange={(e) => set({ to: e.target.value, page: null })} /></Field>
        <Field label="Method"><Select value={get("method")} empty="All" onChange={(v) => set({ method: v, page: null })} options={METHODS} /></Field>
        <Field label="Receipt, reference or student (all dates)"><input name="q" defaultValue={get("q")} /></Field><button>Search</button>
      </form>
      {!list.data ? <Loading error={list.error} /> : <>
        <div className="totals"><div><b>{birr(list.data.total)}</b>Received (Birr)</div>{list.data.by_method.map((m: Data) => <div key={m.method}><b>{birr(m.amount)}</b>{m.method} ({m.count})</div>)}</div>
        {!list.data.results.length ? <div className="sheet">No payments in these days.</div> : <div className="scroll"><table><thead><tr><th>Receipt</th><th>Date</th><th>Student</th><th>Method</th><th>Received by</th><th className="pay">Birr</th></tr></thead>
          <tbody>{list.data.results.map((p: Data) => <tr key={p.id}><td><a href={`/api/fees/receipt/${p.id}`} target="_blank">{p.receipt_no}</a>{p.reversed && <> <Tag state="reversed">Reversed</Tag></>}</td><td>{date(p.paid_on)}</td><td><Link href={`/fees/student/${p.student}`}>{p.student_name}</Link></td><td>{p.method_label}{p.reference && <div className="quiet">{p.reference}</div>}</td><td>{p.received_name}</td><td className="pay">{birr(p.amount)}</td></tr>)}</tbody></table></div>}
        <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} /></>}
    </>
  );
}

const KINDS = [{ id: "other", name: "Other fee" }, { id: "registration", name: "Registration fee" }];
const BLANK = { name: "", kind: "other", grade_level: "", optional: false, due_date: "", fine_type: "none", fine_value: 0, lines: [{ head: "", amount: "" }] };

function Plans() {
  const { years, date, has } = useSession();
  const { get, set } = useUrlState();
  const year = years.find((y) => String(y.id) === get("year")) ?? years.find((y) => y.status === "active") ?? years[0];
  const plans = useApi(year ? `fee-plans?year=${year.id}` : null);
  const grades = useApi("grade-levels"), heads = useApi("fee-heads");
  const { busy, run, note, setMessage } = useAction();
  const [form, setForm] = useState<Data>(null);
  const monthly = (plans.data ?? []).filter((p: Data) => p.kind === "monthly");
  const edit = get("edit"), row = plans.data?.find((p: Data) => String(p.id) === edit);
  const canEdit = has("accountant");
  useEffect(() => { setForm(!edit ? null : edit === "new" ? BLANK : row ? { ...row, grade_level: row.grade_level ?? "" } : null); }, [edit, row?.id]);
  const act = (work: () => Promise<string>) => run(async () => { const text = await work(); await plans.reload(); return text; });
  if (!plans.data) return <Loading error={plans.error} />;
  if (edit && form) {
    const line = (i: number, change: Data) => setForm({ ...form, lines: form.lines.map((l: Data, j: number) => (i === j ? { ...l, ...change } : l)) });
    return (
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(row ? `fee-plans/${row.id}` : "fee-plans", row ? "PATCH" : "POST", { ...form, year: year.id, grade_level: form.grade_level || null, fine_value: form.fine_type === "none" ? 0 : form.fine_value }); set({ edit: null }); return "Saved. Nobody is billed until you choose Bill."; }); }}>
        <h2>{row ? "Change fee plan" : "Add fee plan"}, {year.name}</h2>{note}
        <div className="form">
          <Field label="Name" help="For example Semester 1 fees"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          {form.kind !== "monthly" && <Field label="Kind" help={form.kind === "registration" ? "Billed by itself when a student is registered. Students who already study here are billed with the Bill button." : undefined}><Select value={form.kind} onChange={(v) => setForm({ ...form, kind: v })} options={KINDS} /></Field>}
          <Field label="Grade"><Select value={form.grade_level} empty="All grades" onChange={(v) => setForm({ ...form, grade_level: v })} options={grades.data ?? []} /></Field>
          <Field label="Pay before"><input type="date" required value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} /></Field>
          <Field label="Late fine"><Select value={form.fine_type} onChange={(v) => setForm({ ...form, fine_type: v })} options={[{ id: "none", name: "No fine" }, { id: "fixed", name: "Fixed amount" }, { id: "percent", name: "Percent of the unpaid amount" }]} /></Field>
          {form.fine_type !== "none" && <Field label={form.fine_type === "fixed" ? "Fine (Birr)" : "Fine (%)"}><input type="number" min="0.01" step="0.01" required value={form.fine_value} onChange={(e) => setForm({ ...form, fine_value: e.target.value })} /></Field>}
          <label className="check wide"><input type="checkbox" checked={form.optional} onChange={(e) => setForm({ ...form, optional: e.target.checked })} />Only for chosen students, for example the school bus</label>
        </div>
        <div className="scroll" style={{ margin: "1rem 0" }}><table><thead><tr><th>Fee</th><th>Birr</th><th aria-label="Remove" /></tr></thead><tbody>{form.lines.map((l: Data, i: number) => (
          <tr key={i}><td><Select aria-label="Fee" required value={l.head} empty="Choose" onChange={(v) => line(i, { head: v })} options={heads.data ?? []} /></td><td><input aria-label="Amount" type="number" min="0.01" step="0.01" required value={l.amount} onChange={(e) => line(i, { amount: e.target.value })} /></td>
            <td>{form.lines.length > 1 && <button type="button" className="plain" onClick={() => setForm({ ...form, lines: form.lines.filter((_: Data, j: number) => j !== i) })}>Remove</button>}</td></tr>
        ))}</tbody></table></div>
        {heads.data?.length === 0 && <div className="note warn">Add the fee names first, in the Fee names tab.</div>}
        <div className="actions"><button type="button" onClick={() => setForm({ ...form, lines: [...form.lines, { head: "", amount: "" }] })}>Add fee</button><button className="main-button" disabled={busy}>Save</button><button type="button" onClick={() => { set({ edit: null }); setMessage(null); }}>Cancel</button></div>
      </form>
    );
  }
  return (
    <>
      <div className="head"><Field label="Academic year"><Select value={year?.id} onChange={(v) => set({ year: v })} options={years} /></Field>{canEdit && <div className="actions"><Link className="button" href="/fees/monthly">Add monthly fee</Link><button className="main-button" onClick={() => set({ edit: "new" })}>Add fee plan</button></div>}</div>
      {note}
      {!plans.data.length ? <div className="sheet">No fee plans yet. A plan says what each grade pays and when.</div> : <>{monthly.length > 0 && <section className="panel"><h2>Monthly fees</h2><p className="quiet">Each month is billed by itself on its day, and parents get a reminder before the last day to pay.</p><div className="scroll"><table><thead><tr><th>Month</th><th>Grade</th><th className="num">Birr</th><th>Billed on</th><th>Pay before</th><th className="num">Students billed</th><th className="num">Unpaid</th>{canEdit && <th />}</tr></thead>
        <tbody>{monthly.map((p: Data) => <tr key={p.id}><td><b>{p.name}</b></td><td>{p.grade_name ?? "All grades"}</td><td className="num">{birr(p.lines.reduce((n: number, l: Data) => n + Number(l.amount), 0))}</td><td>{date(p.bill_on)}</td><td>{date(p.due_date)}</td><td className="num">{p.billed}</td><td className="num">{birr(p.unpaid)}</td>
          {canEdit && <td><div className="row-actions">{p.waiting > 0 && <button className="small-button" disabled={busy} onClick={() => confirm(`Make invoices for ${p.waiting} students now?`) && act(async () => { const r = await api(`fee-plans/${p.id}/bill`, "POST", {}); return `${r.invoices} invoices made.`; })}>Bill {p.waiting} now</button>}{!p.billed && <button className="small-button" onClick={() => set({ edit: String(p.id) })}>Change</button>}{!p.billed && <button className="small-button danger" disabled={busy} onClick={() => confirm(`Delete ${p.name}?`) && act(async () => { await api(`fee-plans/${p.id}`, "DELETE"); return "Deleted."; })}>Delete</button>}{p.billed > 0 && p.fine_type !== "none" && p.due_date < today() && <button className="small-button" disabled={busy} onClick={() => confirm("Add the late fine to every overdue invoice of this month? Each invoice gets it only once.") && act(async () => { const r = await api(`fee-plans/${p.id}/fines`, "POST", {}); return r.invoices ? `Fine added to ${r.invoices} invoices.` : "Every overdue invoice already has the fine."; })}>Late fines</button>}</div></td>}</tr>)}</tbody></table></div></section>}
        <div className="columns" style={{ marginTop: "1.25rem" }}>{plans.data.filter((p: Data) => p.kind !== "monthly").map((p: Data) => (
        <section className="sheet" key={p.id}><h2>{p.name}</h2>
          <dl className="facts"><dt>Kind</dt><dd>{p.kind_label}</dd><dt>For</dt><dd>{p.optional ? "Chosen students" : p.grade_name ?? "All grades"}</dd><dt>Pay before</dt><dd>{date(p.due_date)}</dd>{p.lines.map((l: Data) => [<dt key={l.head}>{l.head_name}</dt>, <dd key={`${l.head}a`}>{birr(l.amount)}</dd>])}
            <dt>Late fine</dt><dd>{p.fine_type === "none" ? "None" : p.fine_type === "fixed" ? `${birr(p.fine_value)} Birr` : `${num(p.fine_value)}%`}</dd><dt>Billed</dt><dd>{p.billed} students, {birr(p.unpaid)} Birr unpaid</dd></dl>
          {canEdit && <div className="actions" style={{ marginTop: "1rem" }}>
            {!p.optional && p.waiting > 0 && <button className="main-button" disabled={busy} onClick={() => confirm(`Make invoices for ${p.waiting} students? The prices of this plan freeze after that.`) && act(async () => { const r = await api(`fee-plans/${p.id}/bill`, "POST", {}); return `${r.invoices} invoices made.`; })}>Bill {p.waiting} students</button>}
            {p.billed > 0 && p.fine_type !== "none" && p.due_date < today() && <button disabled={busy} onClick={() => confirm("Add the late fine to every overdue invoice of this plan? Each invoice gets it only once.") && act(async () => { const r = await api(`fee-plans/${p.id}/fines`, "POST", {}); return r.invoices ? `Fine added to ${r.invoices} invoices.` : "Every overdue invoice already has the fine."; })}>Add late fines</button>}
            {!p.billed && <button onClick={() => set({ edit: String(p.id) })}>Change</button>}</div>}
        </section>))}</div></>}
    </>
  );
}

function Requests({ path, help, title, detail }: { path: string; help: string; title: (r: Data) => string; detail: (r: Data) => string }) {
  const { has, user } = useSession();
  const list = useApi(path);
  const { busy, run, note } = useAction();
  const decide = (r: Data, approve: boolean) => run(async () => { await api(`${path}/${r.id}/decide`, "POST", { approve }); await list.reload(); return approve ? "Approved." : "Rejected."; });
  return (
    <><p>{help}</p>{note}
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">No requests yet.</div> : <div className="scroll"><table><thead><tr><th>Student</th><th>Request</th><th>Reason</th><th>Requested by</th><th>Status</th></tr></thead>
        <tbody>{list.data.map((r: Data) => <tr key={r.id}><td><Link href={`/fees/student/${r.student}`}>{r.student_name}</Link></td><td><b>{title(r)}</b><div className="quiet">{detail(r)}</div></td><td>{r.reason}</td><td>{r.requested_name}</td>
          <td>{r.status === "pending" && has("principal") && r.requested_by !== user.id ? <span className="actions"><button disabled={busy} onClick={() => decide(r, true)}>Approve</button><button className="danger" disabled={busy} onClick={() => decide(r, false)}>Reject</button></span> : <Tag state={r.status}>{r.status_label}</Tag>}</td></tr>)}</tbody></table></div>}</>
  );
}

function Discounts() {
  const { has, years } = useSession();
  const heads = useApi("fee-heads");
  const { busy, run, note } = useAction();
  const [student, setStudent] = useState<Data>(null);
  const [version, setVersion] = useState(0);
  const blank = { year: String(years.find((y) => y.status === "active")?.id ?? ""), kind: "sibling", percent: "", head: "", reason: "" };
  const [form, setForm] = useState(blank);
  return (
    <>
      {note}
      {has("accountant") && <div className="sheet"><h2>Ask for a discount</h2>
        {!student ? <StudentSearch onPick={setStudent} /> : (
          <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("discounts", "POST", { ...form, head: form.head || null, student: student.id }); setStudent(null); setForm(blank); setVersion(version + 1); return "Sent to the principal."; }); }}>
            <p><b>{student.name}</b>, {student.class} <button type="button" className="plain" onClick={() => setStudent(null)}>Choose another</button></p>
            <div className="form">
              <Field label="Type"><Select value={form.kind} onChange={(v) => setForm({ ...form, kind: v })} options={[["sibling", "Brother or sister"], ["staff", "Staff child"], ["scholarship", "Scholarship"], ["hardship", "Hardship"], ["other", "Other"]].map(([id, name]) => ({ id, name }))} /></Field>
              <Field label="Discount (%)"><input type="number" min="0.01" max="100" step="0.01" required value={form.percent} onChange={(e) => setForm({ ...form, percent: e.target.value })} /></Field>
              <Field label="Only for fee"><Select value={form.head} empty="All fees" onChange={(v) => setForm({ ...form, head: v })} options={heads.data ?? []} /></Field>
              <Field label="Academic year"><Select required value={form.year} onChange={(v) => setForm({ ...form, year: v })} options={years.filter((y) => y.status !== "closed")} /></Field>
              <Field label="Reason" wide><textarea required maxLength={300} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
            </div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Send request</button></form>)}</div>}
      <Requests key={version} path="discounts" help="A discount works on invoices made after the principal approves it. To change an invoice that already exists, use Adjust on the student's fee page." title={(r) => `${num(r.percent)}% ${r.kind_label}`} detail={(r) => `${r.head_name ?? "All fees"}, ${r.year_name}`} />
    </>
  );
}

export default function Fees() {
  const { has } = useSession();
  const { get, set } = useUrlState({ tab: "collect" });
  const tab = get("tab");
  return (
    <>
      <Head title="Fees" />
      <Tabs items={TABS} value={tab} onPick={(k) => set({ tab: k, edit: null, q: null, state: null, section: null, page: null, from: null, to: null, method: null })} />
      {tab === "collect" && <Collect />}
      {tab === "invoices" && <Invoices />}
      {tab === "receipts" && <Receipts />}
      {tab === "plans" && <Plans />}
      {tab === "discounts" && <Discounts />}
      {tab === "adjustments" && <Requests path="adjustments" help="Issued invoices are never edited. The accountant asks for a change on the student's fee page, and the principal decides here." title={(r) => `${r.kind_label} by ${birr(r.amount)} Birr`} detail={(r) => r.invoice_number} />}
      {tab === "names" && <Records path="fee-heads" title="Fee names" singular="fee name" editable={has("accountant")} fields={[{ key: "name", label: "Name", help: "For example Tuition" }, { key: "active", label: "In use", type: "checkbox", value: true }]} columns={[{ label: "Fee", show: (r) => r.name }, { label: "In use", show: (r) => (r.active ? "Yes" : "No") }]} />}
    </>
  );
}
