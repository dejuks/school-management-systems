"use client";

import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useAction, useUrlState } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";

const KINDS = [["notes", "Notes"], ["syllabus", "Syllabus"], ["worksheet", "Worksheet"], ["past_exam", "Past exam"], ["video", "Video"], ["other", "Other"]].map(([id, name]) => ({ id, name }));

export default function Materials() {
  const { t, has, date } = useSession();
  const { get, set } = useUrlState();
  const staff = has("teacher", "admin", "principal", "director", "registrar", "auditor"), canAdd = has("teacher", "director", "principal");
  const grades = useApi(staff ? "grade-levels" : null), subjects = useApi(staff ? "subjects" : null);
  const list = useApi(`materials${query({ grade_level: get("grade"), subject: get("subject"), kind: get("kind") })}`);
  const { busy, run, note } = useAction();
  if (get("edit") === "new" && canAdd) return (
    <>
      <Head title="Add study material" back={["/materials", "study material"]} />{note}
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); const body = new FormData(e.currentTarget); ["grade_level", "subject", "link"].forEach((k) => !body.get(k) && body.delete(k)); if (!(body.get("file") as File)?.size) body.delete("file"); run(async () => { await api("materials", "POST", body); await list.reload(); set({ edit: null }); return "File added."; }); }}>
        <div className="form">
          <Field label="Title"><input name="title" required maxLength={160} /></Field>
          <Field label="Type"><select name="kind">{KINDS.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select></Field>
          <Field label="Grade"><select name="grade_level"><option value="">All grades</option>{grades.data?.map((g: Data) => <option key={g.id} value={g.id}>{g.name}</option>)}</select></Field>
          <Field label="Subject"><select name="subject"><option value="">All subjects</option>{subjects.data?.map((s: Data) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Video link" help="For example a YouTube address. Write a link or choose a file."><input name="link" type="url" placeholder="https://" /></Field>
          <Field label="File" help="PDF, Word, Excel, PowerPoint or picture, up to 10 MB"><input name="file" type="file" accept=".pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png" /></Field>
        </div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Add file</button></form>
    </>
  );
  return (
    <>
      <Head title={t("Study material")}>{canAdd && <button className="main-button" onClick={() => set({ edit: "new" })}>Add file</button>}</Head>
      {note}
      <div className="filters">
        {staff && <Field label="Grade"><Select value={get("grade")} empty="All" onChange={(v) => set({ grade: v })} options={grades.data ?? []} /></Field>}
        {staff && <Field label="Subject"><Select value={get("subject")} empty="All" onChange={(v) => set({ subject: v })} options={subjects.data ?? []} /></Field>}
        <Field label="Type"><Select value={get("kind")} empty="All" onChange={(v) => set({ kind: v })} options={KINDS} /></Field>
      </div>
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">No files here yet.</div> : <div className="scroll"><table><thead><tr><th>Title</th><th>Type</th><th>Grade</th><th>Subject</th><th>Added</th>{canAdd && <th aria-label="Delete" />}</tr></thead>
        <tbody>{list.data.map((m: Data) => <tr key={m.id}><td>{m.link ? <a href={m.link} target="_blank" rel="noreferrer">{m.title}</a> : <a href={`/api/materials/${m.id}/file`}>{m.title}</a>}<div className="quiet">{m.file_name}</div></td><td>{m.kind_label}</td><td>{m.grade_name ?? "All"}</td><td>{m.subject_name ?? "All"}</td><td>{date(m.at)}<div className="quiet">{m.created_name}</div></td>
          {canAdd && <td>{(m.own || has("director", "principal")) && <button className="plain" disabled={busy} onClick={() => confirm(`Delete ${m.title}?`) && run(async () => { await api(`materials/${m.id}`, "DELETE"); await list.reload(); return "Deleted."; })}>Delete</button>}</td>}</tr>)}</tbody></table></div>}
    </>
  );
}
