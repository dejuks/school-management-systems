"use client";

import { Head, Loading } from "@/components/ui";
import { birr, useApi, type Data } from "@/lib/api";

export default function MyPayslips() {
  const list = useApi("payslips");
  return (
    <>
      <Head title="My payslips" />
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="panel">No payslips yet. They appear here when the payroll is approved.</div> : <section className="panel"><h2>Payslips</h2><div className="scroll"><table><thead><tr><th>Month</th><th className="pay">Gross</th><th className="pay">Tax</th><th className="pay">Pension</th><th className="pay">Net pay</th><th>Status</th><th /></tr></thead><tbody>{list.data.map((s: Data) => <tr key={s.id}><td>{new Date(s.month + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })}</td><td className="pay">{birr(s.gross)}</td><td className="pay">{birr(s.tax)}</td><td className="pay">{birr(s.pension)}</td><td className="pay"><b>{birr(s.net)}</b></td><td>{s.status}</td><td><a href={`/api/payslips/${s.id}`} target="_blank">Open PDF</a></td></tr>)}</tbody></table></div></section>}
    </>
  );
}
