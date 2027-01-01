"use client";

import Link from "next/link";
import { useRef } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, tableToCsv, Tabs, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

export default function Staff() {
  const { t, has, date } = useSession();
  const { get, set } = useUrlState({ view: "cards" });
  const list = useApi(`staff${query({ q: get("q"), department: get("department") })}`);
  const departments = useApi("departments");
  const table = useRef<HTMLTableElement>(null);
  const open = has("admin", "principal", "accountant", "auditor");
  const name = (s: Data) => (open ? <Link href={`/staff/${s.id}`}>{s.user_name}</Link> : s.user_name);
  return (
    <>
      <Head title={t("Staff")} note={list.data && `${list.data.length} people`}>{has("admin") && <Link className="button main-button" href="/users/new">Add staff</Link>}</Head>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")) }); }}>
        <Field label="Department"><Select value={get("department")} empty="All" onChange={(v) => set({ department: v })} options={departments.data ?? []} /></Field>
        <Field label="Name, number or phone"><input name="q" defaultValue={get("q")} /></Field><button>{t("Search")}</button></form>
      <Tabs items={[["cards", "Cards"], ["list", "List"]]} value={get("view")} onPick={(k) => set({ view: k })} />
      {!list.data ? <Loading error={list.error} /> : get("view") === "cards" ? (
        <div className="people">{list.data.map((s: Data) => <div className="tile" key={s.id}><span className="frame-icon">{s.user_name.split(" ").map((w: string) => w[0]).slice(0, 2).join("")}</span><div style={{ minWidth: 0 }}><b>{name(s)}</b><small>{s.staff_no || s.username}</small><small>{s.phone}</small><span className="tag">{s.designation_name ?? s.roles[0]}</span></div></div>)}</div>
      ) : (
        <section className="panel"><div className="tools"><span /><button className="small-button" onClick={() => tableToCsv(table.current, "Staff")}>Excel (CSV)</button></div><div className="scroll"><table ref={table}><thead><tr><th>Name</th><th>Staff number</th><th>Position</th><th>Department</th><th>Phone</th><th>Since</th></tr></thead>
          <tbody>{list.data.map((s: Data) => <tr key={s.id}><td>{name(s)}</td><td>{s.staff_no}</td><td>{s.designation_name ?? s.roles.join(", ")}</td><td>{s.department_name}</td><td>{s.phone}</td><td>{date(s.joined_on)}</td></tr>)}</tbody></table></div></section>
      )}
    </>
  );
}
