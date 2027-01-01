"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { clean, PERSON, teaching } from "@/components/teacher-form";
import { fromForm, Head, Inputs, Loading, toForm, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function NewTeacher() {
  const router = useRouter();
  const subjects = useApi("subjects");
  const fields = [...PERSON, ...teaching(subjects.data)];
  const [values, setValues] = useState<Data>(null);
  const { busy, run, note } = useAction();
  useEffect(() => { if (subjects.data && !values) setValues(toForm(fields)); }, [subjects.data]);
  if (!values) return <Loading error={subjects.error} />;
  return (
    <>
      <Head title="Add teacher" back={["/teachers", "teachers"]} note="This makes a teaching record. A login is not needed, and can be given later." />
      <form onSubmit={(e) => { e.preventDefault(); run(async () => { const made = await api("teachers", "POST", clean(fromForm(fields, values))); router.push(`/teachers/${made.id}?tab=classes`); }); }}>
        <fieldset><legend>Person</legend><div className="form"><Inputs fields={PERSON} values={values} onChange={setValues} /></div></fieldset>
        <fieldset><legend>Teaching</legend><div className="form"><Inputs fields={teaching(subjects.data)} values={values} onChange={setValues} /></div></fieldset>
        {note}
        <button className="main-button" disabled={busy}>Save teacher</button>
      </form>
    </>
  );
}
