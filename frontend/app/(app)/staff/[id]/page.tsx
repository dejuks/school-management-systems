"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Field, fromForm, Head, Inputs, Loading, Select, toForm, useAction, type FieldSpec } from "@/components/ui";
import { api, birr, useApi, type Data } from "@/lib/api";

export default function StaffMember() {
  const { id } = useParams();
  const { has, date } = useSession();
  const staff = useApi(`staff/${id}`), departments = useApi("departments"), jobs = useApi("designations");
  const { busy, run, note } = useAction();
  const fields: FieldSpec[] = [
    { key: "designation", label: "Position", type: "select", optional: true, options: jobs.data ?? [] }, { key: "department", label: "Department", type: "select", optional: true, options: departments.data ?? [] },
    { key: "sex", label: "Sex", type: "select", optional: true, options: [{ id: "F", name: "Female" }, { id: "M", name: "Male" }] }, { key: "joined_on", label: "First working day", type: "date", optional: true },
    { key: "contract", label: "Contract", type: "select", options: [{ id: "permanent", name: "Permanent" }, { id: "contract", name: "Contract" }, { id: "part_time", name: "Part time" }] }, { key: "qualification", label: "Qualification", optional: true },
    { key: "address", label: "Address", optional: true }, { key: "emergency_contact", label: "Emergency contact", optional: true, help: "Name and phone" },
  ];
  const [values, setValues] = useState<Data>(null), [items, setItems] = useState<Data[]>([]), [salary, setSalary] = useState<Data>({});
  const s = staff.data;
  useEffect(() => { if (s) { setValues(toForm(fields, s)); setItems(s.salary_items ?? []); setSalary({ basic_salary: Number(s.basic_salary), in_pension: s.in_pension }); } }, [s]);
  if (!s || !values) return <Loading error={staff.error} />;
  const edit = has("admin", "principal");
  const line = (i: number, change: Data) => setItems(items.map((x, j) => (i === j ? { ...x, ...change } : x)));
  const save = (body: Data) => run(async () => { await api(`staff/${id}`, "PATCH", body); await staff.reload(); return "Saved."; });
  return (
    <>
      <Head title={s.user_name} back={["/staff", "staff"]} note={[s.staff_no, s.designation_name ?? s.roles.join(", "), s.phone, s.email].filter(Boolean).join(", ")}>{has("admin") && <Link className="button" href={`/users/${s.user}`}>Name, roles and password</Link>}</Head>
      {note}
      {!edit ? <section className="panel"><h2>Employment</h2><dl className="facts"><dt>Department</dt><dd>{s.department_name ?? "None"}</dd><dt>Since</dt><dd>{date(s.joined_on) || "Not given"}</dd><dt>Contract</dt><dd>{s.contract_label}</dd><dt>Basic salary</dt><dd>{birr(s.basic_salary)} Birr</dd></dl></section> : (
        <div className="columns">
          <form className="panel" onSubmit={(e) => { e.preventDefault(); save({ ...fromForm(fields, values), sex: values.sex || "" }); }}><h2>Employment</h2><div className="form"><Inputs fields={fields} values={values} onChange={setValues} /></div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Save employment</button></form>
          <form className="panel" onSubmit={(e) => { e.preventDefault(); save({ ...salary, salary_items: items }); }}><h2>Salary</h2>
            <div className="form"><Field label="Basic salary per month (Birr)"><input type="number" min="0" step="0.01" required value={salary.basic_salary} onChange={(e) => setSalary({ ...salary, basic_salary: e.target.value })} /></Field><label className="check"><input type="checkbox" checked={salary.in_pension} onChange={(e) => setSalary({ ...salary, in_pension: e.target.checked })} />In the pension fund</label></div>
            <p style={{ marginTop: "1rem" }}>Allowances and deductions of every month:</p>
            {items.map((x, i) => <div className="filters" key={i}><Select aria-label="Type" value={x.kind} onChange={(v) => line(i, { kind: v })} options={[{ id: "allowance", name: "Allowance" }, { id: "deduction", name: "Deduction" }]} /><input aria-label="Name" placeholder="Name" required value={x.name} onChange={(e) => line(i, { name: e.target.value })} style={{ width: "9rem" }} /><input aria-label="Birr" placeholder="Birr" type="number" min="0" step="0.01" required value={x.amount} onChange={(e) => line(i, { amount: e.target.value })} style={{ width: "7rem" }} />
              {x.kind === "allowance" && <label className="check"><input type="checkbox" checked={x.taxable} onChange={(e) => line(i, { taxable: e.target.checked })} />Taxed</label>}<button type="button" className="plain" onClick={() => setItems(items.filter((_, j) => j !== i))}>Remove</button></div>)}
            <div className="actions"><button type="button" onClick={() => setItems([...items, { kind: "allowance", name: "", amount: "", taxable: true }])}>Add line</button><button className="main-button" disabled={busy}>Save salary</button></div></form>
        </div>
      )}
    </>
  );
}
