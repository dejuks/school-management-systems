"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, birr, newKey, query, useApi, words, type Data } from "@/lib/api";
import { today } from "@/lib/dates";
import { useSession } from "./session";
import { Field, Loading, Select, Tag, useAction } from "./ui";

export const METHODS = [["cash", "Cash"], ["bank", "Bank deposit or transfer"], ["telebirr", "Telebirr"], ["cbe_birr", "CBE Birr"], ["pos", "Card machine (POS)"], ["cheque", "Cheque"]].map(([id, name]) => ({ id, name }));

/** One student's account: what is owed, what is paid, and (for the accountant) the payment form. */
export function StudentFees({ student }: { student: string | number }) {
  const { date } = useSession();
  const account = useApi(`fees/student/${student}`);
  const [done, setDone] = useState<Data>(null);
  const { busy, run, note } = useAction();
  const [edit, setEdit] = useState<Data>(null);
  const d = account.data;
  if (!d) return <Loading error={account.error} />;
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await account.reload(); return text; });
  const ask = (question: string) => (prompt(question) ?? "").trim();
  return (
    <>
      {note}
      {done && <div className="note good" role="status"><p><b>{birr(done.amount)} Birr received. Receipt {done.receipt_no}.</b>{Number(done.credit) > 0 && ` ${birr(done.credit)} Birr is kept as credit for the next invoice.`}</p>
        <a className="button" href={`/api/fees/receipt/${done.id}`} target="_blank">Print receipt</a></div>}
      <div className="totals">
        <div><b className={Number(d.balance) > 0 ? "fail" : ""}>{birr(d.balance)}</b>To pay (Birr)</div>
        {Number(d.credit) > 0 && <div><b>{birr(d.credit)}</b>Credit (Birr)</div>}
        {d.siblings.map((s: Data) => <div key={s.id}><b>{birr(s.balance)}</b><Link href={`/fees/student/${s.id}`}>{s.name}</Link></div>)}
      </div>
      {d.can_collect && <PayForm account={d} onPaid={async (p) => { setDone(p); await account.reload(); }} />}
      {d.can_collect && <BillOptional student={d.student.id} onDone={account.reload} />}
      {edit && (
        <form className="sheet" onSubmit={(e) => { e.preventDefault(); act(async () => { await api("adjustments", "POST", edit); setEdit(null); return "Sent to the principal. The balance changes after approval."; }); }}>
          <h2>Ask to change invoice {edit.number}</h2>
          <div className="form">
            <Field label="Change"><Select value={edit.kind} onChange={(v) => setEdit({ ...edit, kind: v })} options={[{ id: "credit", name: "Reduce the amount" }, { id: "debit", name: "Increase the amount" }]} /></Field>
            <Field label="Amount (Birr)"><input type="number" min="0.01" step="0.01" required value={edit.amount} onChange={(e) => setEdit({ ...edit, amount: e.target.value })} /></Field>
            <Field label="Reason" wide><textarea required maxLength={300} value={edit.reason} onChange={(e) => setEdit({ ...edit, reason: e.target.value })} /></Field>
          </div>
          <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Send request</button><button type="button" onClick={() => setEdit(null)}>Cancel</button></div>
        </form>
      )}
      <h2>Invoices</h2>
      {!d.invoices.length ? <div className="sheet">No invoices yet.</div> : (
        <div className="scroll"><table>
          <thead><tr><th>Invoice</th><th>Due</th><th className="pay">Amount</th><th className="pay">Discount</th><th className="pay">Fine and changes</th><th className="pay">Paid</th><th className="pay">To pay</th><th>Status</th>{(d.can_collect || d.can_approve) && <th aria-label="Actions" />}</tr></thead>
          <tbody>{d.invoices.map((i: Data) => (
            <tr key={i.id}><td><b>{i.plan_name}</b><div className="quiet">{i.number}, {i.year_name}</div><details><summary>Details</summary>{i.lines.map((l: Data) => <div key={l.head}>{l.head}: {birr(l.amount)}{Number(l.discount) > 0 && `, discount ${birr(l.discount)}`}</div>)}{i.cancel_reason && <div>Cancelled: {i.cancel_reason}</div>}</details></td>
              <td>{date(i.due_date)}</td><td className="pay">{birr(i.gross)}</td><td className="pay">{birr(i.discount)}</td><td className="pay">{birr(Number(i.fine) + Number(i.adjusted))}</td><td className="pay">{birr(i.paid)}</td><td className="pay"><b>{birr(i.balance)}</b></td><td><Tag state={i.state}>{words(i.state)}</Tag></td>
              {(d.can_collect || d.can_approve) && <td>{i.state !== "cancelled" && <>
                {d.can_collect && <button className="plain" onClick={() => setEdit({ invoice: i.id, number: i.number, kind: "credit", amount: "", reason: "" })}>Adjust</button>}
                {d.can_approve && Number(i.paid) === 0 && <button className="plain" disabled={busy} onClick={() => { const reason = ask(`Why is invoice ${i.number} cancelled?`); if (reason) act(async () => { await api(`invoices/${i.id}/cancel`, "POST", { reason }); return "Invoice cancelled."; }); }}>Cancel invoice</button>}</>}</td>}</tr>
          ))}</tbody></table></div>
      )}
      <h2>Payments</h2>
      {!d.payments.length ? <div className="sheet">No payments yet.</div> : (
        <div className="scroll"><table><thead><tr><th>Receipt</th><th>Date</th><th>Method</th><th>Used for</th><th className="pay">Birr</th><th aria-label="Actions" /></tr></thead>
          <tbody>{d.payments.map((p: Data) => (
            <tr key={p.id}><td><a href={`/api/fees/receipt/${p.id}`} target="_blank">{p.receipt_no}</a>{p.reversed && <> <Tag state="reversed">Reversed</Tag><div className="quiet">{p.reversal_reason}</div></>}</td><td>{date(p.paid_on)}</td><td>{p.method_label}{p.reference && <div className="quiet">{p.reference}</div>}</td>
              <td>{p.reversed ? "" : p.used_on.map((u: Data) => <div key={u.invoice}>{u.plan}: {birr(u.amount)}</div>)}</td><td className="pay">{birr(p.amount)}</td>
              <td>{d.can_approve && !p.reversed && <button className="plain" disabled={busy} onClick={() => { const reason = ask(`Why is receipt ${p.receipt_no} reversed?`); if (reason) act(async () => { await api(`payments/${p.id}/reverse`, "POST", { reason }); return "Payment reversed. The invoices are open again."; }); }}>Reverse</button>}</td></tr>
          ))}</tbody></table></div>
      )}
    </>
  );
}

function PayForm({ account, onPaid }: { account: Data; onPaid: (p: Data) => Promise<void> }) {
  const fresh = () => ({ amount: Number(account.balance) > 0 ? String(Number(account.balance)) : "", method: "cash", reference: "", paid_on: today(), payer: account.student.guardian, note: "", invoice: "", key: newKey() });
  const [form, setForm] = useState(fresh);
  const { busy, run, note } = useAction();
  const { date } = useSession();
  useEffect(() => setForm(fresh()), [account.balance, account.payments.length]);
  const open = account.invoices.filter((i: Data) => Number(i.balance) > 0);
  const extra = Number(form.amount) - Number(account.balance);
  const set = (change: Data) => setForm({ ...form, ...change });
  return (
    <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await onPaid(await api("payments", "POST", { ...form, student: account.student.id, invoice: form.invoice || null })); }); }}>
      <h2>Receive a payment</h2>
      {note}
      <div className="form">
        <Field label="Amount (Birr)" help={extra > 0 ? `${birr(extra)} Birr more than owed. It stays as credit.` : undefined}><input type="number" min="0.01" step="0.01" required value={form.amount} onChange={(e) => set({ amount: e.target.value })} /></Field>
        <Field label="Method"><Select value={form.method} onChange={(v) => set({ method: v })} options={METHODS} /></Field>
        {form.method !== "cash" && <Field label="Transaction reference" help="From the bank slip or the mobile money message."><input required value={form.reference} onChange={(e) => set({ reference: e.target.value })} /></Field>}
        <Field label="Date"><input type="date" required max={today()} value={form.paid_on} onChange={(e) => set({ paid_on: e.target.value })} /></Field>
        <Field label="Paid by"><input value={form.payer} onChange={(e) => set({ payer: e.target.value })} /></Field>
        {open.length > 1 && <Field label="Pay first"><Select value={form.invoice} empty="The oldest invoice" onChange={(v) => set({ invoice: v })} options={open.map((i: Data) => ({ id: i.id, name: `${i.plan_name}, due ${date(i.due_date)}` }))} /></Field>}
      </div>
      <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Save payment</button>
    </form>
  );
}

function BillOptional({ student, onDone }: { student: number; onDone: () => Promise<void> }) {
  const { years } = useSession();
  const year = years.find((y) => y.status === "active");
  const plans = useApi(year ? `fee-plans${query({ year: year.id })}` : null);
  const [plan, setPlan] = useState("");
  const { busy, run, note } = useAction();
  if (!plans.data?.length) return null;
  return (
    <form className="filters" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`fee-plans/${plan}/bill`, "POST", { student }); setPlan(""); await onDone(); return "Invoice added."; }); }}>
      <Field label="Add a fee for this student"><Select required value={plan} empty="Choose a fee plan" onChange={setPlan} options={plans.data} /></Field>
      <button disabled={busy}>Add invoice</button>
      {note}
    </form>
  );
}
