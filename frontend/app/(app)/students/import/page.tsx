"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Select, useAction } from "@/components/ui";
import { api, type Data } from "@/lib/api";

export default function ImportStudents() {
  const { years } = useSession();
  const open = years.filter((y) => y.status !== "closed");
  const [year, setYear] = useState(String(open.find((y) => y.status === "active")?.id ?? open[0]?.id ?? ""));
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Data>(null);
  const { busy, run, note } = useAction();
  const send = (commit: boolean) => run(async () => {
    const body = new FormData();
    body.set("year", year);
    body.set("file", file!);
    if (commit) body.set("commit", "1");
    const result = await api("students/import", "POST", body);
    setReport(result);
    if (result.saved) return `${result.total} students imported.`;
  });
  return (
    <>
      <Head title="Import students" back={["/students", "students"]} note="Nothing is saved until you have seen the check and every row is correct." />
      {note}
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); send(false); }}>
        <p>Fill in <a href="/api/students/import-template">the template</a> in Excel, then save it as &quot;CSV UTF-8&quot;. Dates look like 2012-05-14.</p>
        <div className="filters" style={{ margin: 0 }}>
          <Field label="Academic year"><Select value={year} onChange={setYear} options={open} required /></Field>
          <Field label="File"><input type="file" accept=".csv" required onChange={(e) => { setFile(e.target.files?.[0] ?? null); setReport(null); }} /></Field>
          <button className="main-button" disabled={busy || !file}>Check the file</button>
        </div>
      </form>
      {report && !report.saved && (
        <>
          <div className={`note ${report.errors ? "bad" : "good"}`}>
            <p>{report.errors ? `${report.errors} of ${report.total} rows need correction. Fix them in Excel and check the file again.` : `All ${report.total} rows are correct.`}</p>
            {!report.errors && <button className="main-button" disabled={busy} onClick={() => send(true)}>Import {report.total} students</button>}
          </div>
          <div className="scroll"><table><thead><tr><th className="num">Row</th><th>Name</th><th>Grade</th><th>Section</th><th>Check</th></tr></thead>
            <tbody>{report.rows.map((r: Data) => <tr key={r.row}><td className="num">{r.row}</td><td>{r.name}</td><td>{r.grade}</td><td>{r.section}</td><td className={r.errors.length ? "fail" : ""}>{r.errors.join("; ") || "Correct"}</td></tr>)}</tbody></table></div>
        </>
      )}
    </>
  );
}
