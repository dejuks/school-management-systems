"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Head, Loading, useAction } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

export default function ChooseQuestions() {
  const { id } = useParams();
  const router = useRouter();
  const exam = useApi(`online-exams/${id}`), all = useApi("questions");
  const [chosen, setChosen] = useState<number[]>([]), [every, setEvery] = useState(false);
  const { busy, run, note } = useAction();
  useEffect(() => { if (exam.data) setChosen(exam.data.questions); }, [exam.data]);
  if (!exam.data || !all.data) return <Loading error={exam.error || all.error} />;
  const rows = all.data.filter((q: Data) => every || q.subject_name === exam.data.subject_name || chosen.includes(q.id));
  const marks = all.data.filter((q: Data) => chosen.includes(q.id)).reduce((s: number, q: Data) => s + Number(q.marks), 0);
  return (
    <>
      <Head title={`Questions of ${exam.data.title}`} back={[`/online-exams/${id}`, "exam"]}><Link className="button" href="/questions">Write new questions</Link></Head>
      {note}
      <section className="panel"><h2>{exam.data.subject_name}</h2><label className="check"><input type="checkbox" checked={every} onChange={(e) => setEvery(e.target.checked)} />Show other subjects too</label>
        {!rows.length && <p>There are no questions for this subject yet.</p>}
        {rows.map((q: Data) => <label className="question check" key={q.id} style={{ alignItems: "start" }}><input type="checkbox" checked={chosen.includes(q.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, q.id] : chosen.filter((c) => c !== q.id))} /><span><b>{q.text}</b><span className="quiet" style={{ display: "block" }}>{q.options.join(" / ")}, {num(q.marks)} marks</span></span></label>)}</section>
      <div className="savebar"><button className="main-button" disabled={busy} onClick={() => run(async () => { await api(`online-exams/${id}`, "PATCH", { questions: chosen }); router.push(`/online-exams/${id}`); })}>Save questions</button><span>{chosen.length} chosen, {marks} marks</span></div>
    </>
  );
}
