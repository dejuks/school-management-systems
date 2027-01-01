"use client";

import { birr, type Data } from "@/lib/api";

const name = (iso: string) => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" });

/** Money received (fees and other income) next to money spent, month by month. */
export function MoneyChart({ months }: { months: Data[] }) {
  const rows = months.map((m) => ({ month: m.month, income: Number(m.fees) + Number(m.income), expense: Number(m.expense) }));
  const top = Math.max(1, ...rows.flatMap((r) => [r.income, r.expense]));
  return (
    <>
      <p className="quiet" style={{ fontSize: "0.9rem" }}>Highest month: {birr(top === 1 ? 0 : top)} Birr</p>
      <div className="months">
        {rows.map((r) => {
          const text = `${name(r.month)}: received ${birr(r.income)}, spent ${birr(r.expense)} Birr`;
          return <div key={r.month} role="img" aria-label={text} title={text}><i style={{ height: `${(r.income * 100) / top}%` }} /><i style={{ height: `${(r.expense * 100) / top}%` }} /></div>;
        })}
      </div>
      <div className="month-names" aria-hidden="true">{rows.map((r) => <span key={r.month}>{name(r.month)}</span>)}</div>
      <div className="key"><span>Received</span><span>Spent</span></div>
    </>
  );
}
