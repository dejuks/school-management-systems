"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Head, Inputs, Loading, Logins, Tag, toForm, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { USER_FIELDS } from "@/lib/roles";

export default function EditUser() {
  const { id } = useParams();
  const user = useApi(`users/${id}`);
  const [values, setValues] = useState<Data>(null);
  const [made, setMade] = useState<Data[]>([]);
  const { busy, run, note } = useAction();
  const u = user.data;
  useEffect(() => { if (u) setValues(toForm(USER_FIELDS, u)); }, [u]);
  if (!u || !values) return <Loading error={user.error} />;
  return (
    <>
      <Head title={u.name} back={["/users", "users"]}>
        <Tag state={u.is_active ? "active" : "withdrawn"}>{u.is_active ? "Active" : "Deactivated"}</Tag>
        <button disabled={busy} onClick={() => confirm("Create a new temporary password? The present password stops working.") && run(async () => { const r = await api(`users/${id}/reset-password`, "POST", {}); setMade([{ name: u.name, username: u.username, password: r.temporary_password }]); })}>Reset password</button>
        <button className={u.is_active ? "danger" : ""} disabled={busy} onClick={() => run(async () => { await api(`users/${id}/set-active`, "POST", { active: !u.is_active }); await user.reload(); return u.is_active ? "Deactivated and signed out everywhere." : "Activated."; })}>{u.is_active ? "Deactivate" : "Activate"}</button>
      </Head>
      {note}
      <Logins logins={made} />
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`users/${id}`, "PATCH", values); await user.reload(); return "Saved."; }); }}>
        <div className="form"><Inputs fields={USER_FIELDS} values={values} onChange={setValues} /></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Save</button>
      </form>
    </>
  );
}
