"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Select, Tag, useUrlState } from "@/components/ui";
import { ROLES } from "@/lib/roles";
import { query, useApi, words, type Data } from "@/lib/api";

export default function Users() {
  const { t, date } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const list = useApi(`users${query({ q: get("q"), role: get("role"), page: get("page") })}`);
  return (
    <>
      <Head title="User accounts" note={<>Who can sign in, and with which roles. Teachers have their own list under <Link href="/teachers">Teachers</Link>. Parent and student accounts are made when a student is enrolled.</>}><Link className="button main-button" href="/users/new">Add account</Link></Head>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="Name, username or phone"><input name="q" defaultValue={get("q")} /></Field><button>{t("Search")}</button>
        <Field label="Role"><Select value={get("role")} empty="All roles" onChange={(v) => set({ role: v, page: null })} options={ROLES} /></Field>
      </form>
      {!list.data ? <Loading error={list.error} /> : <div className="scroll"><table><thead><tr><th>Name</th><th>Username</th><th>Roles</th><th>Last sign-in</th><th>Status</th></tr></thead>
        <tbody>{list.data.results.map((u: Data) => <tr key={u.id}><td><Link href={`/users/${u.id}`}>{u.name}</Link></td><td>{u.username}</td><td>{u.roles.map(words).join(", ")}</td><td>{u.last_login ? date(u.last_login) : "Never"}</td><td><Tag state={u.is_active ? "active" : "withdrawn"}>{u.is_active ? "Active" : "Deactivated"}</Tag></td></tr>)}</tbody></table></div>}
      {list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}
