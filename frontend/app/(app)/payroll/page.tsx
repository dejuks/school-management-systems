"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const monthName = (iso: string) => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });

export default function Payroll() {
  const { t, has, date } = useSession();
  const list = useApi("payroll");
  const router = useRouter();
  const [month, setMonth] = useState(today().slice(0, 7));
  const { busy, run, note } = useAction();
  const table = <section className="panel"><h2>Payrolls</h2>{!list.data ? <Loading error={list.error} /> : !list.data.length ? <p>No payroll yet.</p> : <div className="scroll"><table><thead><tr><th>Month</th><th>Prepared by</th><th>Approved by</th><th>Paid on</th><th>Status</th></tr></thead><tbody>{list.data.map((r: Data) => <tr key={r.id}><td><Link href={`/payroll/${r.id}`}>{monthName(r.month)}</Link></td><td>{r.prepared_by_name}</td><td>{r.approved_by_name}</td><td>{date(r.paid_on)}</td><td><Tag state={r.status === "paid" ? "paid" : r.status}>{r.status_label}</Tag></td></tr>)}</tbody></table></div>}</section>;
  return (
    <>
      <Head title={t("Payroll")} note="The accountant prepares, the principal approves, the accountant pays." />
      {!has("accountant") ? table : <div className="split"><form className="panel" onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("payroll", "POST", { month: `${month}-01` }); router.push(`/payroll/${r.id}`); }); }}><h2>Prepare a month</h2>{note}<p>Salaries, allowances and deductions come from the staff directory.</p><Field label="Month"><input type="month" required max={today().slice(0, 7)} value={month} onChange={(e) => setMonth(e.target.value)} /></Field><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Prepare payroll</button></form>{table}</div>}
    </>
  );
}
