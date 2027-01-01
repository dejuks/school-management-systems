"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Head, Loading, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

const CHOICES = [["done", "Done"], ["partly", "Partly"], ["late", "Late"], ["missing", "Not done"]];

export default function CheckHomework() {
  const { id } = useParams();
  const { t, date } = useSession();
  const router = useRouter();
  const sheet = useApi(`homework/${id}/checks`);
  const [rows, setRows] = useState<Data[]>([]);
  const { busy, run, note } = useAction();
  const d = sheet.data;
  useEffect(() => { if (d) setRows(d.rows); }, [d]);
  if (!d) return <Loading error={sheet.error} />;
  const change = (i: number, value: Data) => setRows(rows.map((r, j) => (i === j ? { ...r, ...value } : r)));
  return (
    <>
      <Head title={d.homework.title} back={["/homework", "homework"]} note={`${d.homework.section_label}, ${d.homework.subject_name}, due ${date(d.homework.due_on)}`}>
        {d.homework.file_name && <a className="button" href={`/api/homework/${id}/file`}>Download file</a>}
        {d.can_edit && <button className="danger" disabled={busy} onClick={() => confirm("Delete this homework and its checks?") && run(async () => { await api(`homework/${id}`, "DELETE"); router.push("/homework"); })}>Delete</button>}
      </Head>
      {note}
      {d.homework.text && <div className="sheet">{d.homework.text}</div>}
      <div className="scroll"><table className="register"><thead><tr><th>No</th><th>{t("Name")}</th><th>Result</th><th>Note for the family</th></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={r.enrollment}><td>{i + 1}</td><td>{r.name}</td>
          <td><div className="choices" role="group" aria-label={`Homework of ${r.name}`}>{CHOICES.map(([k, v]) => <button key={k} type="button" className={k === "missing" ? "absent" : k === "late" ? "late" : ""} disabled={!d.can_edit} aria-pressed={r.status === k} onClick={() => change(i, { status: r.status === k ? "" : k })}>{v}</button>)}</div></td>
          <td><input aria-label={`Note for ${r.name}`} disabled={!d.can_edit} maxLength={200} value={r.note} onChange={(e) => change(i, { note: e.target.value })} /></td></tr>)}</tbody></table></div>
      {d.can_edit && <div className="savebar"><button type="button" onClick={() => setRows(rows.map((r) => ({ ...r, status: r.status || "done" })))}>Mark the rest as done</button>
        <button className="main-button" disabled={busy} onClick={() => run(async () => { await api(`homework/${id}/checks`, "PUT", { rows }); await sheet.reload(); return "Saved. Families can see the result."; })}>Save</button></div>}
    </>
  );
}
