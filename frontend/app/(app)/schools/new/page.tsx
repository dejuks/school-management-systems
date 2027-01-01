"use client";

import Link from "next/link";
import { useState } from "react";
import { useSchoolFields } from "@/components/school-form";
import { Field, fromForm, Head, Inputs, Loading, toForm, useAction } from "@/components/ui";
import { api, type Data } from "@/lib/api";

export default function NewSchool() {
  const fields = useSchoolFields();
  const { busy, run, note } = useAction();
  const [values, setValues] = useState<Data>(null);
  const [admin, setAdmin] = useState({ admin_first_name: "", admin_last_name: "", admin_username: "" });
  const [made, setMade] = useState<Data>(null);
  if (!fields) return <Loading />;
  const now = values ?? toForm(fields);
  if (made) return (
    <>
      <Head title={`${made.name} is ready`} />
      <div className="note good" role="status"><p><b>Give these sign-in details to the school now.</b> The password is shown only once. The school chooses its own password at the first sign-in.</p>
        <dl className="facts"><dt>Username</dt><dd>{made.username}</dd><dt>Temporary password</dt><dd>{made.temporary_password}</dd></dl></div>
      <p>The levels, usual subjects, this school year, marking and promotion rules are already filled in. The school checks them, adds its sections and teachers, and can register students.</p>
      <div className="actions"><Link className="button main-button" href={`/schools/${made.id}`}>Open the school</Link><button onClick={() => { setMade(null); setValues(null); setAdmin({ admin_first_name: "", admin_last_name: "", admin_username: "" }); }}>Add another school</button></div>
    </>
  );
  return (
    <>
      <Head title="Add school" back={["/schools", "schools"]} />
      <form onSubmit={(e) => { e.preventDefault(); run(async () => { setMade(await api("schools", "POST", { ...fromForm(fields, now), ...admin })); window.scrollTo(0, 0); }); }}>
        <fieldset><legend>The school</legend><div className="form"><Inputs fields={fields} values={now} onChange={setValues} /></div></fieldset>
        <fieldset><legend>Its administrator</legend><p>This person gets an account for this school only, and can add all other staff.</p>
          <div className="form">
            <Field label="First name"><input required value={admin.admin_first_name} onChange={(e) => setAdmin({ ...admin, admin_first_name: e.target.value })} /></Field>
            <Field label="Father's name"><input required value={admin.admin_last_name} onChange={(e) => setAdmin({ ...admin, admin_last_name: e.target.value })} /></Field>
            <Field label="Username" help="One for all schools, for example boku.admin"><input required autoComplete="off" value={admin.admin_username} onChange={(e) => setAdmin({ ...admin, admin_username: e.target.value })} /></Field>
          </div></fieldset>
        {note}
        <button className="main-button" disabled={busy}>{busy ? "Creating…" : "Create school"}</button>
      </form>
    </>
  );
}
