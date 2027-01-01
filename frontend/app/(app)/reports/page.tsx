"use client";

import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

export default function Reports() {
  const { t, years } = useSession();
  const { get, set } = useUrlState({ from: today().slice(0, 8) + "01", to: today() });
  const list = useApi("reports");
  const key = get("report"), year = get("year") || String(years.find((y) => y.status === "active")?.id ?? "");
  const where = { year, from: get("from"), to: get("to") };
  const report = useApi(key ? `reports/${key}${query(where)}` : null);
  if (!list.data) return <Loading error={list.error} />;
  const groups = [...new Set(list.data.map((r: Data) => r.group))] as string[];
  const chosen = list.data.find((r: Data) => r.key === key);
  const number = (i: number) => report.data.rows.length > 0 && report.data.rows.every((r: Data) => r[i] === null || r[i] === "" || typeof r[i] === "number" || /^-?[\d.]+%?$/.test(String(r[i])));
  return (
    <>
      <Head title={chosen?.title ?? t("Reports")} back={key ? ["/reports", "reports"] : undefined} />
      {!key ? <div className="columns" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(17rem, 1fr))" }}>{groups.map((g) => <section className="panel" key={g}><h2>{g}</h2><ul className="todo">{list.data.filter((r: Data) => r.group === g).map((r: Data) => <li key={r.key}><button className="plain" style={{ textAlign: "left" }} onClick={() => set({ report: r.key })}>{r.title}</button></li>)}</ul></section>)}</div> : (
        <section className="panel"><div className="tools"><span className="filters" style={{ margin: 0 }}><Field label="Academic year"><Select value={year} onChange={(v) => set({ year: v })} options={years} /></Field>{chosen?.dates && <><Field label="From"><input type="date" value={get("from")} onChange={(e) => set({ from: e.target.value })} /></Field><Field label="To"><input type="date" value={get("to")} onChange={(e) => set({ to: e.target.value })} /></Field></>}</span>
          <span className="actions"><a className="button small-button" href={`/api/reports/${key}${query({ ...where, csv: 1 })}`}>Excel (CSV)</a><button className="small-button" onClick={() => window.print()}>Print</button></span></div>
          {!report.data ? <Loading error={report.error} /> : !report.data.rows.length ? <p>There is nothing to report for this choice.</p> : <><div className="scroll"><table><thead><tr>{report.data.columns.map((c: string, i: number) => <th key={c} className={number(i) ? "num" : ""}>{c}</th>)}</tr></thead><tbody>{report.data.rows.map((r: Data[], i: number) => <tr key={i}>{r.map((v, j) => <td key={j} className={number(j) ? "num" : ""}>{typeof v === "number" ? v.toLocaleString("en-US") : v}</td>)}</tr>)}</tbody></table></div><span className="quiet">{report.data.rows.length} rows</span></>}</section>
      )}
    </>
  );
}
