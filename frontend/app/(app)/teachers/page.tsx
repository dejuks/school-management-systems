"use client";

import Link from "next/link";
import { useRef } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, tableToCsv, Tag, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

const STATUS = [{ id: "active", name: "Teaching" }, { id: "study", name: "On study leave" }, { id: "left", name: "Left the school" }, { id: "all", name: "All" }];

export default function Teachers() {
  const { t, has } = useSession();
  const { get, set } = useUrlState({ status: "active" });
  const list = useApi(`teachers${query({ q: get("q"), subject: get("subject"), status: get("status") })}`);
  const subjects = useApi("subjects");
  const table = useRef<HTMLTableElement>(null);
  const rows: Data[] = list.data ?? [];
  return (
    <>
      <Head title={t("Teachers")} note="Teaching records: who they are, what they can teach, and their classes. Login accounts are under User accounts.">{has("admin", "principal", "director") && <Link className="button main-button" href="/teachers/new">Add teacher</Link>}</Head>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")) }); }}>
        <Field label="Name, number or phone"><input name="q" type="search" key={get("q")} defaultValue={get("q")} /></Field>
        <Field label="Subject"><Select value={get("subject")} empty="All" onChange={(v) => set({ subject: v })} options={subjects.data ?? []} /></Field>
        <Field label="Status"><Select value={get("status")} onChange={(v) => set({ status: v })} options={STATUS} /></Field>
        <button>{t("Search")}</button>
      </form>
      {!list.data ? <Loading error={list.error} /> : <>
        <div className="totals">{[["Teachers", rows.length], ["Women", rows.filter((r) => r.sex === "F").length], ["Men", rows.filter((r) => r.sex === "M").length], ["Without classes", rows.filter((r) => !r.classes).length], ["Without a login", rows.filter((r) => !r.has_login).length]].map(([k, v]) => <div key={k}><b>{v}</b>{k}</div>)}</div>
        {!rows.length ? <div className="panel">No teacher matches.</div> : <section className="panel"><div className="tools"><span /><button className="small-button" onClick={() => tableToCsv(table.current, "Teachers")}>Excel (CSV)</button></div>
          <div className="scroll"><table ref={table}><thead><tr><th>Teacher</th><th>Number</th><th>Education</th><th>Can teach</th><th className="num">Classes</th><th className="num">Periods a week</th><th>Login</th><th>Status</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.id}><td><Link href={`/teachers/${r.id}`}><b>{r.name}</b></Link><div className="quiet">{r.phone}</div></td><td>{r.staff_no}</td><td>{r.education_label || "–"}{r.field_of_study && <div className="quiet">{r.field_of_study}</div>}</td><td>{r.subject_names.join(", ") || <span className="quiet">Not recorded</span>}</td><td className="num">{r.classes}</td><td className={`num ${r.periods > r.max_periods ? "fail" : ""}`}>{r.periods} of {r.max_periods}</td><td>{r.has_login ? r.username : <span className="quiet">None</span>}</td><td><Tag state={r.status === "active" ? "active" : r.status === "left" ? "withdrawn" : "pending"}>{r.status_label}</Tag></td></tr>)}</tbody></table></div></section>}
      </>}
    </>
  );
}
