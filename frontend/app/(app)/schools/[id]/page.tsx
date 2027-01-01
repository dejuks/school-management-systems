"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { ExamTable } from "@/components/overview";
import { Place } from "@/components/school-bits";
import { useSchoolFields } from "@/components/school-form";
import { Field, fromForm, Head, Inputs, Loading, Tag, toForm, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function SchoolPage() {
  const { id } = useParams();
  const school = useApi(`schools/${id}`);
  const fields = useSchoolFields();
  const { busy, run, note } = useAction();
  const [edit, setEdit] = useState<Data>(null);
  const [login, setLogin] = useState<Data>(null);
  const [extra, setExtra] = useState("");
  const s = school.data;
  if (!s) return <Loading error={school.error} />;
  const act = (work: () => Promise<string | void>) => run(async () => { const text = await work(); await school.reload(); return text; });
  const password = (body: Data) => act(async () => { setLogin(await api(`schools/${id}/admin-password`, "POST", body)); });
  if (edit && fields) return (
    <form onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`schools/${id}`, "PATCH", fromForm(fields, edit)); setEdit(null); return "Saved."; }); }}>
      <Head title={`Change ${s.name}`} />{note}
      <div className="panel"><div className="form"><Inputs fields={fields} values={edit} onChange={setEdit} /></div></div>
      <div className="actions"><button className="main-button" disabled={busy}>Save</button><button type="button" onClick={() => setEdit(null)}>Cancel</button></div>
    </form>
  );
  const most = Math.max(1, ...s.grades.map((g: Data) => g.girls + g.boys));
  return (
    <>
      <Head title={s.name} back={["/schools", "schools"]} note={`${s.code}, ${s.levels}, ${s.ownership_label.toLowerCase()}`}>
        {!s.active && <Tag state="suspended">Closed</Tag>}
        {s.can_edit && <button onClick={() => setEdit(toForm(fields ?? [], s))} disabled={!fields}>Change</button>}
        {s.can_edit && <button className={s.active ? "danger" : ""} disabled={busy} onClick={() => confirm(s.active ? `Close ${s.name}? Nobody of this school can sign in until you open it again. Nothing is deleted.` : `Open ${s.name} again?`) && act(async () => { await api(`schools/${id}/set-active`, "POST", { active: !s.active }); return s.active ? "Closed." : "Open again."; })}>{s.active ? "Close school" : "Open school"}</button>}
      </Head>
      {note}
      {login && <div className="note good" role="status"><p><b>Give these to the school now. They are shown only once.</b></p><dl className="facts"><dt>Username</dt><dd>{login.username}</dd><dt>Temporary password</dt><dd>{login.temporary_password}</dd></dl></div>}
      <div className="totals">{[["Students", s.students], ["Girls", s.girls], ["Boys", s.boys], ["Teachers", s.teachers], ["Sections", s.sections]].map(([k, v]) => <div key={k}><b>{v}</b>{k}</div>)}</div>
      <div className="columns" style={{ marginBottom: "1.25rem" }}>
        <section className="panel"><h2>Where it is</h2><dl className="facts" style={{ marginBottom: "1rem" }}>{s.chain.map((a: Data) => [<dt key={a.id}>{a.kind}</dt>, <dd key={`${a.id}n`}>{a.name}</dd>])}{s.kebele && <><dt>Kebele</dt><dd>{s.kebele}</dd></>}{!s.chain.length && <><dt>Woreda</dt><dd className="fail">Not set</dd></>}<dt>Phone</dt><dd>{s.phone || "–"}</dd><dt>Email</dt><dd>{s.email || "–"}</dd><dt>Principal</dt><dd>{s.principal_name || "–"}</dd></dl><Place latitude={s.latitude} longitude={s.longitude} name={s.name} /></section>
        <section className="panel"><h2>Students by grade</h2>{!s.grades.length ? <p>No students yet.</p> : <><div className="bars">{s.grades.map((g: Data) => [<span key={`${g.name}n`}>{g.name}</span>, <span key={`${g.name}b`} className="bar" role="img" aria-label={`${g.girls} girls, ${g.boys} boys`}><i style={{ width: `${(g.girls * 100) / most}%` }} /><i style={{ width: `${(g.boys * 100) / most}%` }} /></span>, <span key={`${g.name}t`} className="num">{g.girls + g.boys}</span>])}</div><div className="key"><span>Girls</span><span>Boys</span></div></>}</section>
      </div>
      <section className="panel"><h2>Website</h2><div className="rule-row"><p>{!s.website.allowed ? "Closed by the platform. Visitors see a short notice." : s.website.on ? <>Open. <a href={`/site?school=${s.code}`} target="_blank">See the website</a></> : "The school has not switched its website on."}</p>
        {s.can_edit && <button className={s.website.allowed ? "danger" : ""} disabled={busy} onClick={() => confirm(s.website.allowed ? "Close this school's website? The school cannot open it again by itself. Nothing is deleted." : "Allow this school to have a website again?") && act(async () => { await api(`schools/${id}/website`, "POST", { allowed: !s.website.allowed }); return s.website.allowed ? "The website is closed." : "The school can use its website again."; })}>{s.website.allowed ? "Close website" : "Allow website"}</button>}</div></section>
      <ExamTable exams={s.exams} />
      {s.can_edit && <section className="panel"><h2>Administrators of this school</h2>
        {s.admins.length > 0 && <div className="scroll"><table><thead><tr><th>Name</th><th>Username</th><th>Last sign-in</th><th /></tr></thead><tbody>{s.admins.map((a: Data) => <tr key={a.id}><td>{a.name}</td><td>{a.username}{!a.active && <> <Tag state="suspended">Stopped</Tag></>}</td><td>{a.last_login ? new Date(a.last_login).toLocaleDateString("en-GB") : "Never"}</td><td className="right"><button className="small-button" disabled={busy} onClick={() => confirm(`Give ${a.username} a new temporary password? The present one stops working.`) && password({ user: a.id })}>New password</button> <button className={`small-button ${a.active ? "danger" : ""}`} disabled={busy} onClick={() => confirm(a.active ? `Stop ${a.username}? This person cannot sign in until you allow it again. The school goes on.` : `Allow ${a.username} to sign in again?`) && act(async () => { await api(`schools/${id}/admin-active`, "POST", { user: a.id, active: !a.active }); return a.active ? `${a.username} is stopped.` : `${a.username} can sign in again.`; })}>{a.active ? "Stop" : "Allow"}</button></td></tr>)}</tbody></table></div>}
        <form className="filters" style={{ margin: 0 }} onSubmit={(e) => { e.preventDefault(); password({ username: extra }); setExtra(""); }}><Field label="Another administrator: username"><input required autoComplete="off" value={extra} onChange={(e) => setExtra(e.target.value)} /></Field><button disabled={busy}>Add administrator</button></form></section>}
    </>
  );
}
