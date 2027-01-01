"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { Field, Head, Loading, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function CoursePage() {
  const { id } = useParams();
  const course = useApi(`courses/${id}`);
  const [at, setAt] = useState(0);
  const { busy, run, note } = useAction();
  const c = course.data;
  if (!c) return <Loading error={course.error} />;
  const lesson = c.lessons[Math.min(at, c.lessons.length - 1)];
  const done = c.lessons.filter((l: Data) => l.done).length;
  return (
    <>
      <Head title={c.title} back={["/courses", "courses"]} note={c.description}>{!c.published && <Tag state="draft" />}</Head>
      {note}
      <div className="split">
        <div>
          <section className="panel"><h2>Lessons</h2>{c.is_student && c.lessons.length > 0 && <div className="meter-row">{done} of {c.lessons.length} finished<div className="meter"><i style={{ width: `${(done * 100) / c.lessons.length}%` }} /></div></div>}
            {!c.lessons.length && <p>No lessons yet.</p>}<ol style={{ paddingLeft: "1.2rem", margin: 0 }}>{c.lessons.map((l: Data, i: number) => <li key={l.id}><button className="plain" aria-current={l.id === lesson?.id ? "true" : undefined} style={{ textAlign: "left", fontWeight: l.id === lesson?.id ? 700 : 400 }} onClick={() => setAt(i)}>{l.title}</button>{l.done && <Tag state="done" />}</li>)}</ol></section>
          {c.can_edit && <form className="panel" onSubmit={(e) => { e.preventDefault(); const form = e.currentTarget, body = new FormData(form); body.set("course", String(id)); if (!(body.get("file") as File)?.size) body.delete("file"); run(async () => { await api("course-lessons", "POST", body); form.reset(); await course.reload(); return "Lesson added."; }); }}><h2>Add lesson</h2><div className="form"><Field label="Title"><input name="title" required /></Field><Field label="Order"><input name="order" type="number" min="1" required defaultValue={c.lessons.length + 1} /></Field><Field label="Text (optional)"><textarea name="text" /></Field><Field label="Video link (optional)"><input name="video" type="url" placeholder="https://" /></Field><Field label="File (optional)"><input name="file" type="file" accept=".pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png" /></Field></div><button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Add lesson</button></form>}
        </div>
        {lesson && <article className="panel"><h2>{lesson.title}</h2><div style={{ whiteSpace: "pre-wrap", maxWidth: "70ch" }}>{lesson.text}</div>
          <div className="actions" style={{ marginTop: "1.2rem" }}>{lesson.video && <a className="button" href={lesson.video} target="_blank" rel="noreferrer">Watch the video</a>}{lesson.file_name && <a className="button" href={`/api/course-lessons/${lesson.id}/file`}>Download {lesson.file_name}</a>}
            {c.is_student && <button className={lesson.done ? "" : "main-button"} disabled={busy} onClick={() => run(async () => { await api(`course-lessons/${lesson.id}/done`, "POST", { done: !lesson.done }); await course.reload(); if (!lesson.done && at < c.lessons.length - 1) setAt(at + 1); })}>{lesson.done ? "Mark as not finished" : "I finished this lesson"}</button>}
            {c.can_edit && <button className="danger" disabled={busy} onClick={() => confirm(`Delete ${lesson.title}?`) && run(async () => { await api(`course-lessons/${lesson.id}`, "DELETE"); await course.reload(); return "Deleted."; })}>Delete lesson</button>}</div></article>}
      </div>
    </>
  );
}
