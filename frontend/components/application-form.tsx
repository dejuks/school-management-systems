"use client";

import { useState, type FormEvent } from "react";
import type { Data } from "@/lib/api";
import { fromForm, Inputs, toForm, type FieldSpec } from "./ui";

/** Shared by the public form and the registrar's form, so both collect the same information. */
export function ApplicationForm({ options, row, busy, submit, label }: { options: Data; row?: Data; busy: boolean; submit: (v: Data) => void; label: string }) {
  const student: FieldSpec[] = [
    { key: "first_name", label: "First name" },
    { key: "father_name", label: "Father's name" },
    { key: "grandfather_name", label: "Grandfather's name", optional: true },
    { key: "sex", label: "Sex", type: "select", options: [{ id: "F", name: "Female" }, { id: "M", name: "Male" }] },
    { key: "birth_date", label: "Birth date", type: "date", help: "Gregorian calendar" },
    { key: "birth_place", label: "Birth place", optional: true },
    { key: "mother_name", label: "Mother's full name", optional: true },
    { key: "address", label: "Home address", optional: true },
  ];
  const [values, setValues] = useState<Data>(null);
  const grade = options.grade_levels.find((g: Data) => String(g.id) === String(values?.grade_level ?? row?.grade_level));
  const place: FieldSpec[] = [
    { key: "year", label: "Academic year", type: "select", options: options.years, value: options.years.length === 1 ? options.years[0].id : "" },
    { key: "grade_level", label: "Grade", type: "select", options: options.grade_levels },
    ...(grade?.uses_streams ? [{ key: "stream", label: "Stream", type: "select", options: options.streams } as FieldSpec] : []),
    { key: "previous_school", label: "Previous school", optional: true },
    { key: "previous_average", label: "Last year's average", type: "number", optional: true },
  ];
  const family: FieldSpec[] = [
    { key: "guardian_name", label: "Full name" },
    { key: "guardian_relationship", label: "Relationship", type: "select", options: options.relationships },
    { key: "guardian_phone", label: "Phone", help: "For example 0911234567" },
    { key: "guardian_email", label: "Email", type: "email", optional: true },
  ];
  const all = [...student, ...place, ...family];
  const current = { ...toForm(all, row), ...values };
  const send = (e: FormEvent) => {
    e.preventDefault();
    submit({ ...fromForm(all, current), ...(grade?.uses_streams ? {} : { stream: null }) });
  };
  return (
    <form onSubmit={send}>
      <fieldset><legend>Student</legend><div className="form"><Inputs fields={student} values={current} onChange={setValues} /></div></fieldset>
      <fieldset><legend>Place requested</legend><div className="form"><Inputs fields={place} values={current} onChange={setValues} /></div></fieldset>
      <fieldset><legend>Parent or guardian</legend><div className="form"><Inputs fields={family} values={current} onChange={setValues} /></div></fieldset>
      <button className="main-button" disabled={busy}>{label}</button>
    </form>
  );
}
