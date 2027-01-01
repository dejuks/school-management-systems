"use client";

import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, tableToCsv, Tag, useAction } from "@/components/ui";
import { api, birr, useApi, type Data } from "@/lib/api";

const COLUMNS = [["basic", "Basic"], ["allowances", "Allowances"], ["gross", "Gross"], ["tax", "Income tax"], ["pension", "Pension"], ["deductions", "Other deductions"], ["net", "Net pay"]];

export default function PayrollMonth() {
  const { id } = useParams();
  const { has, user } = useSession();
  const router = useRouter();
  const run_ = useApi(`payroll/${id}`);
  const table = useRef<HTMLTableElement>(null);
  const [line, setLine] = useState<Data>(null);
  const { busy, run, note } = useAction();
  const d = run_.data;
  if (!d) return <Loading error={run_.error} />;
  const edit = has("accountant") && d.status === "draft";
  const title = new Date(d.month + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await run_.reload(); return text; });
  return (
    <>
      <Head title={`Payroll, ${title}`} back={["/payroll", "payroll"]} note={`Prepared by ${d.prepared_by_name}`}>
        <Tag state={d.status}>{d.status_label}</Tag><button onClick={() => tableToCsv(table.current, `Payroll ${title}`)}>Excel (CSV)</button>
        {edit && <button className="danger" disabled={busy} onClick={() => confirm("Delete this draft?") && run(async () => { await api(`payroll/${id}`, "DELETE"); router.push("/payroll"); })}>Delete draft</button>}
        {has("principal") && d.status === "draft" && d.prepared_by !== user.id && <button className="main-button" disabled={busy} onClick={() => confirm(`Approve the payroll of ${title}?`) && act(async () => { await api(`payroll/${id}/approve`, "POST", {}); return "Approved. The accountant can pay now."; })}>Approve</button>}
        {has("accountant") && d.status === "approved" && <button className="main-button" disabled={busy} onClick={() => confirm("Mark as paid? The cost is written into Expenses.") && act(async () => { await api(`payroll/${id}/pay`, "POST", {}); return "Paid. The cost is in Expenses and the staff can open their payslips."; })}>Mark as paid</button>}
      </Head>
      {note}
      <div className="totals"><div><b>{birr(d.total.net)}</b>Net pay (Birr)</div><div><b>{birr(d.total.tax)}</b>Income tax</div><div><b>{birr(Number(d.total.pension) + Number(d.total.employer_pension))}</b>Pension, both shares</div><div><b>{birr(Number(d.total.gross) + Number(d.total.employer_pension))}</b>Cost for the school</div></div>
      {line && <form className="panel" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`payroll/${id}/item`, "POST", line); setLine(null); return "Payslip changed."; }); }}><h2>Add a line for {line.who}</h2><div className="filters"><Field label="Type"><Select value={line.kind} onChange={(v) => setLine({ ...line, kind: v })} options={[{ id: "deduction", name: "Deduction" }, { id: "allowance", name: "Allowance" }]} /></Field><Field label="Name"><input required value={line.name} onChange={(e) => setLine({ ...line, name: e.target.value })} /></Field><Field label="Birr"><input type="number" min="0.01" step="0.01" required value={line.amount} onChange={(e) => setLine({ ...line, amount: e.target.value })} /></Field>
        {line.kind === "allowance" && <label className="check"><input type="checkbox" checked={line.taxable} onChange={(e) => setLine({ ...line, taxable: e.target.checked })} />Taxed</label>}<button className="main-button" disabled={busy}>Add</button><button type="button" onClick={() => setLine(null)}>Cancel</button></div></form>}
      <div className="scroll"><table ref={table} className="register"><thead><tr><th>No</th><th>Name</th>{COLUMNS.map(([k, v]) => <th key={k} className="pay">{v}</th>)}<th data-skip>Payslip</th></tr></thead>
        <tbody>{d.slips.map((s: Data, i: number) => <tr key={s.id}><td>{i + 1}</td><td>{s.name}{s.items.map((x: Data) => <div key={x.id} className="quiet" style={{ fontSize: "0.9rem" }}>{x.name}: {x.kind === "deduction" && "-"}{birr(x.amount)}{edit && <button className="plain" aria-label={`Remove ${x.name}`} disabled={busy} onClick={() => act(async () => { await api(`payroll/${id}/item`, "POST", { slip: s.id, remove: x.id }); })}>Remove</button>}</div>)}</td>
          {COLUMNS.map(([k]) => <td key={k} className="pay">{k === "net" ? <b>{birr(s[k])}</b> : birr(s[k])}</td>)}<td data-skip><a href={`/api/payslips/${s.id}`} target="_blank">PDF</a>{edit && <button className="plain" onClick={() => { setLine({ slip: s.id, who: s.name, kind: "deduction", name: "", amount: "", taxable: true }); window.scrollTo({ top: 0 }); }}>Add line</button>}</td></tr>)}</tbody></table></div>
    </>
  );
}
