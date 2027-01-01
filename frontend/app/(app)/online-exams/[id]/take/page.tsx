"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Head, Loading } from "@/components/ui";
import { api, num, type Data } from "@/lib/api";

export default function TakeExam() {
  const { id } = useParams();
  const [d, setD] = useState<Data>(null), [error, setError] = useState(""), [left, setLeft] = useState(0), [busy, setBusy] = useState(false);
  const [answers, setAnswers] = useState<Record<string, number[]>>({});
  const latest = useRef(answers), offset = useRef(0), sent = useRef(false);
  latest.current = answers;
  const load = useCallback(async () => {
    try {
      const x = await api(`online-exams/${id}/start`, "POST", {});
      offset.current = Date.parse(x.now) - Date.now(); // trust the server's clock, not the student's
      setD(x);
      setAnswers(x.answers);
      setLeft(Math.max(0, Math.floor((Date.parse(x.deadline) - Date.parse(x.now)) / 1000)));
    } catch (e) { setError((e as Error).message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  const send = useCallback(async (finish: boolean) => {
    if (sent.current) return;
    if (finish) { sent.current = true; setBusy(true); }
    try {
      const r = await api(`online-exams/${id}/answer`, "POST", { answers: latest.current, finish });
      setError("");
      if (r.done) { sent.current = true; await load(); }
    } catch (e) { setError((e as Error).message); if (finish) sent.current = false; }
    setBusy(false);
  }, [id, load]);
  useEffect(() => {
    if (!d || d.done) return;
    const timer = setInterval(() => {
      const seconds = Math.floor((Date.parse(d.deadline) - (Date.now() + offset.current)) / 1000);
      setLeft(Math.max(0, seconds));
      if (seconds <= 0) send(true);
    }, 1000);
    return () => clearInterval(timer);
  }, [d, send]);
  if (!d) return <Loading error={error} />;
  if (d.done) return (
    <>
      <Head title={d.title} back={["/online-exams", "online exams"]} />
      <div className={`note ${d.passed ? "good" : ""}`}><b>You have {num(d.score)} of {num(d.out_of)} marks.</b> {d.passed ? "You passed." : ""}{!d.questions.length && " The right answers appear here after the exam closes for everyone."}</div>
      {d.questions.length > 0 && <section className="panel"><h2>Answers</h2>{d.questions.map((q: Data) => <div className="question" key={q.id}><b>{q.text}</b>{q.options.map((o: string, i: number) => <div key={i}><span className={`tag ${q.correct.includes(i) ? "good" : (d.answers[q.id] ?? []).includes(i) ? "bad" : ""}`}>{o}</span>{(d.answers[q.id] ?? []).includes(i) && " your answer"}</div>)}</div>)}</section>}
    </>
  );
  const choose = (q: Data, i: number) => {
    const now = answers[q.id] ?? [];
    const next = { ...answers, [q.id]: q.many ? (now.includes(i) ? now.filter((x) => x !== i) : [...now, i]) : [i] };
    setAnswers(next);
    latest.current = next;
    send(false);
  };
  const done = d.questions.filter((q: Data) => (answers[q.id] ?? []).length).length;
  return (
    <>
      <Head title={d.title} note={d.instructions} />
      {error && <div className="note bad" role="alert">{error} Your answers stay on this page. Keep it open.</div>}
      <section className="panel">{d.questions.map((q: Data, n: number) => <fieldset key={q.id} style={{ border: 0, padding: "0.5rem 0", margin: 0 }} className="question"><legend style={{ fontSize: "1rem" }}>{n + 1}. {q.text}</legend><div className="quiet">{num(q.marks)} {Number(q.marks) === 1 ? "mark" : "marks"}{q.many && ", more than one right answer"}</div>
        {q.options.map((o: string, i: number) => <label key={i}><input type={q.many ? "checkbox" : "radio"} name={`q${q.id}`} checked={(answers[q.id] ?? []).includes(i)} onChange={() => choose(q, i)} /><span>{o}</span></label>)}</fieldset>)}</section>
      <div className="savebar"><b role="timer" className={left < 60 ? "fail" : ""}>{Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} left</b><span>{done} of {d.questions.length} answered. Saved as you go.</span><button className="main-button" disabled={busy} onClick={() => confirm(done < d.questions.length ? `${d.questions.length - done} questions have no answer. Hand in anyway?` : "Hand in your exam?") && send(true)}>Hand in</button></div>
    </>
  );
}
