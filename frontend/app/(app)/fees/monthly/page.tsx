"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useAction } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const FINES = [{ id: "none", name: "No fine" }, { id: "fixed", name: "Fixed amount" }, { id: "percent", name: "Percent of the unpaid amount" }];

export default function MonthlyFee() {
  const { years, date, has } = useSession();
  const router = useRouter();
  const open = years.filter((y) => y.status !== "closed"), first = open.find((y) => y.status === "active") ?? open[0];
  const [form, setForm] = useState<Data>({ year: "", calendar: "ethiopian", name: "Monthly fee", due_day: 10, grades: [], fine_type: "none", fine_value: 0 });
  const [lines, setLines] = useState<Data[]>([{ head: "", amount: "" }]), [months, setMonths] = useState<string[]>([]);
  const year = form.year || first?.id;
  const list = useApi(year && has("accountant") ? `fee-plans/monthly${query({ year, calendar: form.calendar })}` : null), heads = useApi("fee-heads"), grades = useApi("grade-levels");
  const { busy, run, note } = useAction();
  useEffect(() => { setMonths((list.data ?? []).map((m: Data) => m.id)); }, [list.data]);
  const set = (x: Data) => setForm({ ...form, ...x }), line = (i: number, x: Data) => setLines(lines.map((l, j) => (i === j ? { ...l, ...x } : l)));
  const flip = (all: Data[], id: Data) => (all.includes(id) ? all.filter((x) => x !== id) : [...all, id]);
  const back: [string, string] = ["/fees?tab=plans", "fee plans"];
  if (!has("accountant")) return <div className="note warn">The accountant sets the fees.</div>;
  if (list.error) return <><Head title="Monthly fee" back={back} /><div className="note warn">{list.error}</div></>;
  return (
    <>
      <Head title="Monthly fee" back={back} note="Makes one fee for every chosen month and grade. Each month is billed by itself, and parents get a reminder before the last day to pay." />
      {!year ? <div className="note warn">There is no open academic year.</div> : (
        <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("fee-plans/monthly", "POST", { ...form, year, months, lines, fine_value: form.fine_type === "none" ? 0 : form.fine_value }); router.push("/fees?tab=plans"); }); }}>
          <fieldset><legend>Fee</legend><div className="form">
            <Field label="Academic year"><Select value={year} onChange={(v) => set({ year: v })} options={open} /></Field>
            <Field label="Name"><input required maxLength={60} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
            <Field label="Last day to pay" help="The day of the month, for example 10"><input type="number" required min="1" max="30" value={form.due_day} onChange={(e) => set({ due_day: e.target.value })} /></Field>
            <Field label="Late fine"><Select value={form.fine_type} onChange={(v) => set({ fine_type: v })} options={FINES} /></Field>
            {form.fine_type !== "none" && <Field label={form.fine_type === "fixed" ? "Fine (Birr)" : "Fine (%)"}><input type="number" min="0.01" step="0.01" required value={form.fine_value} onChange={(e) => set({ fine_value: e.target.value })} /></Field>}</div>
            <div className="scroll" style={{ margin: "1rem 0" }}><table><thead><tr><th>Fee</th><th>Birr each month</th><th aria-label="Remove" /></tr></thead><tbody>{lines.map((l, i) => <tr key={i}><td><Select aria-label="Fee" required value={l.head} empty="Choose" onChange={(v) => line(i, { head: v })} options={heads.data ?? []} /></td><td><input aria-label="Amount" type="number" min="0.01" step="0.01" required value={l.amount} onChange={(e) => line(i, { amount: e.target.value })} /></td><td>{lines.length > 1 && <button type="button" className="plain" onClick={() => setLines(lines.filter((_, j) => j !== i))}>Remove</button>}</td></tr>)}</tbody></table></div>
            <button type="button" onClick={() => setLines([...lines, { head: "", amount: "" }])}>Add fee</button>
            {heads.data?.length === 0 && <div className="note warn" style={{ marginTop: "1rem" }}>Add the <Link href="/fees?tab=names">fee names</Link> first, for example Tuition.</div>}</fieldset>
          <fieldset><legend>Grades</legend><p className="quiet">Grades with another price get their own fee: save this one, then add another. No choice means all grades pay the same.</p>
            <div className="actions" style={{ gap: "0.25rem 1.25rem" }}>{(grades.data ?? []).map((g: Data) => <label className="check" key={g.id}><input type="checkbox" checked={form.grades.includes(g.id)} onChange={() => set({ grades: flip(form.grades, g.id) })} />{g.name}</label>)}</div></fieldset>
          <fieldset><legend>Months</legend><div className="form" style={{ marginBottom: "1rem" }}><Field label="Calendar"><Select value={form.calendar} onChange={(v) => set({ calendar: v })} options={[{ id: "ethiopian", name: "Ethiopian" }, { id: "gregorian", name: "Gregorian" }]} /></Field></div>
            {!list.data ? <Loading /> : <div className="month-grid">{list.data.map((m: Data) => <label className="check" key={m.id}><input type="checkbox" checked={months.includes(m.id)} onChange={() => setMonths(flip(months, m.id))} /><span>{m.name}<small className="quiet" style={{ display: "block" }}>from {date(m.start)}</small></span></label>)}</div>}</fieldset>
          {note}
          <button className="main-button" disabled={busy || !months.length}>{busy ? "Saving…" : `Make ${months.length * Math.max(1, form.grades.length)} monthly fees`}</button>
        </form>
      )}
    </>
  );
}
