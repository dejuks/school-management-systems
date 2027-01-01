"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

const EMPTY = { role: "officer", first_name: "", last_name: "", username: "", area: "" };

export default function Offices() {
  const { user } = useSession();
  const list = useApi("offices"), areas = useApi("areas");
  const { busy, run, note } = useAction();
  const [form, setForm] = useState(EMPTY);
  const [login, setLogin] = useState<Data>(null);
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await list.reload(); return text; });
  const set = (k: string, v: string) => setForm({ ...form, [k]: v });
  return (
    <>
      <Head title="Education offices" note="An office sees the numbers of every school in its city, sub-city, zone or woreda. It does not see student names." />
      {note}
      {login && <div className="note good" role="status"><p><b>Give these now. They are shown only once.</b></p><dl className="facts"><dt>Username</dt><dd>{login.username}</dd><dt>Temporary password</dt><dd>{login.temporary_password}</dd></dl></div>}
      <div className="split">
        <form className="panel" onSubmit={(e) => { e.preventDefault(); act(async () => { setLogin(await api("offices", "POST", form)); setForm(EMPTY); }); }}>
          <h2>Add account</h2>
          <div className="form">
            <Field label="Type"><Select value={form.role} onChange={(v) => set("role", v)} options={[{ id: "officer", name: "Education office" }, { id: "platform", name: "Platform administrator" }]} /></Field>
            {form.role === "officer" && <Field label="Place it looks after"><Select required value={form.area} onChange={(v) => set("area", v)} empty="Choose" options={(areas.data ?? []).map((a: Data) => ({ id: a.id, name: `${a.full_name} (${a.kind_label.toLowerCase()})` }))} /></Field>}
            <Field label="First name"><input required value={form.first_name} onChange={(e) => set("first_name", e.target.value)} /></Field>
            <Field label="Father's name"><input value={form.last_name} onChange={(e) => set("last_name", e.target.value)} /></Field>
            <Field label="Username"><input required autoComplete="off" value={form.username} onChange={(e) => set("username", e.target.value)} /></Field>
          </div>
          <button className="main-button" style={{ marginTop: "1.1rem" }} disabled={busy}>Create account</button>
        </form>
        <section className="panel"><h2>Accounts</h2>{!list.data ? <Loading error={list.error} /> : <div className="scroll"><table><thead><tr><th>Name</th><th>Username</th><th>Sees</th><th>Status</th><th /></tr></thead>
          <tbody>{list.data.map((u: Data) => <tr key={u.id}><td>{u.name}<div className="quiet">{u.role === "platform" ? "Platform administrator" : "Education office"}</div></td><td>{u.username}</td><td>{u.area_name}</td><td><Tag state={u.active ? "active" : "suspended"}>{u.active ? "Active" : "Off"}</Tag></td>
            <td>{u.id !== user.id && <span className="actions"><button className="small-button" disabled={busy} onClick={() => confirm(`New password for ${u.username}?`) && act(async () => { setLogin(await api(`offices/${u.id}/change`, "POST", {})); })}>New password</button><button className="small-button" disabled={busy} onClick={() => act(async () => { await api(`offices/${u.id}/change`, "POST", { active: !u.active }); return "Saved."; })}>{u.active ? "Switch off" : "Switch on"}</button></span>}</td></tr>)}</tbody></table></div>}</section>
      </div>
    </>
  );
}
