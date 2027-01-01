"use client";

import Link from "next/link";
import { useState } from "react";
import { Head, Inputs, Logins, toForm, useAction } from "@/components/ui";
import { api, type Data } from "@/lib/api";
import { ROLES, USER_FIELDS } from "@/lib/roles";

// A teacher, parent or student starts as a record, not as an account.
const FIELDS = USER_FIELDS.map((f) => (f.key === "roles" ? { ...f, options: ROLES.filter((r) => !["teacher", "parent", "student"].includes(r.id)) } : f));

export default function NewUser() {
  const [values, setValues] = useState<Data>(toForm(FIELDS));
  const [made, setMade] = useState<Data[]>([]);
  const { busy, run, note } = useAction();
  return (
    <>
      <Head title="Add account" back={["/users", "user accounts"]} note={<>For office staff. Add a teacher under <Link href="/teachers/new">Teachers</Link>, then give the login there.</>} />
      {note}
      <Logins logins={made} />
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { const u = await api("users", "POST", values); setMade([{ name: u.name, username: u.username, password: u.temporary_password }]); setValues(toForm(FIELDS)); window.scrollTo(0, 0); }); }}>
        <div className="form"><Inputs fields={FIELDS} values={values} onChange={setValues} /></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Create account</button>
      </form>
    </>
  );
}
