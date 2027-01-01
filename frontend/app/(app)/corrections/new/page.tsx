"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field, Head, Loading, Select, useAction, useUrlState } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

export default function NewCorrection() {
  const { get } = useUrlState();
  const router = useRouter();
  const grid = useApi(get("sheet") ? `sheets/${get("sheet")}/grid` : null);
  const { busy, run, note } = useAction();
  const [form, setForm] = useState({ new_status: "scored", new_score: "", reason: "" });
  if (!grid.data) return <Loading error={grid.error} />;
  const row = grid.data.rows.find((r: Data) => String(r.enrollment) === get("enrollment"));
  const assessment = grid.data.assessments.find((a: Data) => String(a.id) === get("assessment"));
  if (!row || !assessment) return <Loading error="This mark was not found. Open the mark sheet and choose the mark again." />;
  const old = row.marks[assessment.id];
  return (
    <>
      <Head title="Ask for a mark correction" back={[`/marks/${get("sheet")}`, "mark sheet"]} />
      {note}
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { const c = await api("corrections", "POST", { ...form, enrollment: row.enrollment, assessment: assessment.id }); router.push(`/corrections/${c.id}`); }); }}>
        <dl className="facts" style={{ marginBottom: "1.25rem" }}><dt>Student</dt><dd>{row.name}</dd><dt>Subject</dt><dd>{grid.data.sheet.subject_name}, {grid.data.sheet.term_name}</dd><dt>Assessment</dt><dd>{assessment.name}, out of {num(assessment.max_mark)}</dd><dt>Present mark</dt><dd>{!old ? "Not entered" : old.status === "scored" ? num(old.score) : old.status}</dd></dl>
        <div className="form">
          <Field label="New result"><Select value={form.new_status} onChange={(v) => setForm({ ...form, new_status: v })} options={[{ id: "scored", name: "Mark" }, { id: "absent", name: "Absent" }, { id: "exempt", name: "Exempt" }]} /></Field>
          {form.new_status === "scored" && <Field label="New mark"><input type="number" step="0.01" min="0" max={Number(assessment.max_mark)} required value={form.new_score} onChange={(e) => setForm({ ...form, new_score: e.target.value })} /></Field>}
          <Field label="Reason" wide help="For example: adding error on the paper, or make-up exam."><textarea required value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
        </div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Send request</button>
      </form>
    </>
  );
}
