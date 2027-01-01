"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Documents } from "@/components/documents";
import { ApplicationForm } from "@/components/application-form";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Logins, Select, Tag, useAction } from "@/components/ui";
import { api, ApiError, num, query, useApi, type Data } from "@/lib/api";

export default function ApplicationPage() {
  const { id } = useParams();
  const { has, date, years } = useSession();
  const app = useApi(`applications/${id}`);
  const docs = useApi(`documents?application=${id}`);
  const options = useApi("public/options");
  const a = app.data;
  const sections = useApi(a?.status === "offered" ? `sections${query({ year: a.year, grade_level: a.grade_level })}` : null);
  const { busy, run, note } = useAction();
  const [change, setChange] = useState(false);
  const [review, setReview] = useState<Data>({ note: "", offer_expires: "" });
  const [score, setScore] = useState<string | null>(null);
  const [place, setPlace] = useState<Data>({ section: "", create_logins: true, enrolled_on: "" });
  const [same, setSame] = useState<Data[]>([]);
  const [done, setDone] = useState<Data>(null);
  if (!a) return <Loading error={app.error} />;
  const canEdit = has("registrar", "principal");
  const year = years.find((y) => y.id === a.year);
  const fitting = (sections.data ?? []).filter((s: Data) => !a.stream || !s.stream || s.stream === a.stream);
  const steps = [["submitted", "Submitted"], ["under_review", "Under review"], ["assessment", "Entrance assessment"], ["offered", "Accepted"], ["enrolled", "Enrolled"]];
  const at = steps.findIndex(([k]) => k === a.status);

  const enroll = (confirmed: boolean) => run(async () => {
    try {
      const result = await api(`applications/${id}/enroll`, "POST", { ...place, enrolled_on: place.enrolled_on || null, confirm_not_duplicate: confirmed });
      setDone(result);
      setSame([]);
      await app.reload();
      return `Enrolled. The student number is ${result.student_no}.`;
    } catch (e) {
      if (e instanceof ApiError && e.data?.duplicates) setSame(e.data.duplicates);
      throw e;
    }
  });

  return (
    <>
      <Head title={a.full_name} back={["/admissions", "admissions"]} note={`${a.application_no}, ${a.online ? "online application" : "registered at the office"}, ${date(a.created_at)}`}>
        <Tag state={a.status}>{a.status_label}</Tag>
        {canEdit && a.status !== "enrolled" && <button onClick={() => setChange(!change)}>{change ? "Stop editing" : "Change details"}</button>}
      </Head>
      {at >= 0 && <ol className="steps">{steps.map(([k, v], i) => <li key={k} className={i < at || a.status === "enrolled" ? "done" : i === at ? "now" : ""}>{v}</li>)}</ol>}
      {note}
      {done && <><Logins logins={done.logins} /><p><Link className="button main-button" href={`/students/${done.student}`}>Open student record</Link></p></>}
      {!done && a.student && <p><Link href={`/students/${a.student}`}>Open the student record</Link></p>}
      {a.duplicates.length > 0 && !same.length && (
        <div className="note warn"><p><b>Possible duplicate.</b> Check before you accept:</p>
          {a.duplicates.map((d: Data) => <div key={d.type + d.id}><Link href={d.type === "student" ? `/students/${d.id}` : `/admissions/${d.id}`}>{d.name}</Link> ({d.number})</div>)}</div>
      )}
      {change && options.data ? (
        <ApplicationForm options={options.data} row={a} busy={busy} label="Save changes" submit={(values) => run(async () => { await api(`applications/${id}`, "PATCH", values); await app.reload(); setChange(false); return "Saved."; })} />
      ) : (
        <div className="columns">
          <section className="sheet"><h2>Applicant</h2>
            <dl className="facts">
              <dt>Grade</dt><dd>{a.grade_name} {a.stream_name}</dd><dt>Academic year</dt><dd>{a.year_name}</dd>
              <dt>Sex</dt><dd>{a.sex === "F" ? "Female" : "Male"}</dd><dt>Birth date</dt><dd>{date(a.birth_date)}</dd>
              <dt>Mother</dt><dd>{a.mother_name || "Not given"}</dd><dt>Address</dt><dd>{a.address || "Not given"}</dd>
              <dt>Previous school</dt><dd>{a.previous_school || "None"}</dd><dt>Last average</dt><dd>{num(a.previous_average) || "Not given"}</dd>
              <dt>Guardian</dt><dd>{a.guardian_name}, {a.guardian_phone}</dd>
              <dt>Entrance score</dt><dd>{num(a.entrance_score) || "Not entered"}</dd>
              {a.decision_note && <><dt>Decision note</dt><dd>{a.decision_note}</dd></>}
              {a.offer_expires && <><dt>Offer expires</dt><dd>{date(a.offer_expires)}</dd></>}
            </dl>
          </section>
          {canEdit && a.status === "offered" && (
            <form className="sheet" onSubmit={(e) => { e.preventDefault(); enroll(false); }}>
              <h2>Enroll the student</h2>
              <div className="form">
                <Field label="Section" help={sections.data && !fitting.length ? "This grade has no sections yet. You can place the student later." : undefined}>
                  <Select value={place.section} onChange={(v) => setPlace({ ...place, section: v })} empty="Place later" options={fitting.map((s: Data) => ({ id: s.id, name: `${s.label}: ${s.students} of ${s.capacity} places used` }))} />
                </Field>
                <Field label="First day" help="Terms that ended before this day are left out of the student's result.">
                  <input type="date" min={year?.start_date} max={year?.end_date} value={place.enrolled_on || year?.start_date || ""} onChange={(e) => setPlace({ ...place, enrolled_on: e.target.value })} />
                </Field>
                <label className="check wide"><input type="checkbox" checked={place.create_logins} onChange={(e) => setPlace({ ...place, create_logins: e.target.checked })} />Create sign-in accounts for the student and the guardian</label>
              </div>
              {same.length > 0 && <div className="note warn" style={{ marginTop: "1rem" }}>{same.map((d) => <p key={d.id}><Link href={`/students/${d.id}`}>{d.name}</Link> ({d.number}) is already registered.</p>)}
                <button type="button" disabled={busy} onClick={() => enroll(true)}>This is a different person, enroll</button></div>}
              <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Enroll student</button></div>
            </form>
          )}
          {canEdit && a.moves.length > 0 && (
            <section className="sheet"><h2>Decision</h2>
              {["under_review", "assessment", "submitted"].includes(a.status) && (
                <form className="filters" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`applications/${id}`, "PATCH", { entrance_score: score || null }); await app.reload(); return "Score saved."; }); }}>
                  <Field label="Entrance score"><input type="number" step="any" min="0" max="100" value={score ?? num(a.entrance_score)} onChange={(e) => setScore(e.target.value)} /></Field>
                  <button disabled={busy}>Save score</button>
                </form>
              )}
              <div className="form">
                <Field label="Note" wide help="Required for a rejection or the waiting list."><textarea value={review.note} onChange={(e) => setReview({ ...review, note: e.target.value })} /></Field>
                {a.moves.some((m: Data) => m.status === "offered") && <Field label="Offer expires (optional)"><input type="date" value={review.offer_expires} onChange={(e) => setReview({ ...review, offer_expires: e.target.value })} /></Field>}
              </div>
              <div className="actions" style={{ marginTop: "1rem" }}>
                {a.moves.map((m: Data) => (
                  <button key={m.status} disabled={busy} className={m.status === "offered" ? "main-button" : ["rejected", "withdrawn"].includes(m.status) ? "danger" : ""}
                    onClick={() => run(async () => { await api(`applications/${id}/move`, "POST", { status: m.status, ...review }); setReview({ note: "", offer_expires: "" }); await app.reload(); return `The application is now: ${m.label}.`; })}>
                    {m.status === "offered" ? "Accept" : m.status === "rejected" ? "Reject" : m.status === "withdrawn" ? "Withdraw" : m.status === "waitlisted" ? "Put on waiting list" : `Move to ${m.label.toLowerCase()}`}
                  </button>
                ))}
              </div>
            </section>
          )}
          <Documents owner="application" id={a.id} rows={docs.data ?? []} reload={docs.reload} canEdit={canEdit} />
        </div>
      )}
    </>
  );
}
