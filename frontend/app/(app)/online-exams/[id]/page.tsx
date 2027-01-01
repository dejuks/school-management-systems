"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useSession } from "@/components/session";
import { Head, Loading, Tag, useAction } from "@/components/ui";
import { api, num, useApi, type Data } from "@/lib/api";

export default function ExamResults() {
  const { id } = useParams();
  const { has } = useSession();
  const page = useApi(`online-exams/${id}/results`);
  const { busy, run, note } = useAction();
  const d = page.data;
  if (!d) return <Loading error={page.error} />;
  const x = d.exam, teach = has("teacher", "director", "principal");
  const done = d.rows.filter((r: Data) => r.state === "done");
  const passed = done.filter((r: Data) => Number(r.score) * 100 >= Number(r.out_of) * x.pass_percent).length;
  return (
    <>
      <Head title={x.title} back={["/online-exams", "online exams"]} note={`${x.section_label}, ${x.subject_name}, ${x.count} questions, ${x.minutes} minutes`}>
        <Tag state={x.published ? "published" : "draft"} />{teach && <Link className="button" href={`/online-exams/${id}/questions`}>Choose questions</Link>}
        {teach && <button className={x.published ? "" : "main-button"} disabled={busy} onClick={() => run(async () => { await api(`online-exams/${id}`, "PATCH", { published: !x.published }); await page.reload(); return x.published ? "Hidden from the students." : "Published. The class is notified."; })}>{x.published ? "Hide" : "Publish"}</button>}</Head>
      {note}
      <div className="totals"><div><b>{done.length} of {d.rows.length}</b>Handed in</div><div><b>{passed}</b>Passed</div><div><b>{done.length ? `${Math.round((done.reduce((s: number, r: Data) => s + Number(r.score) / Number(r.out_of), 0) * 100) / done.length)}%` : "–"}</b>Average</div></div>
      <div className="scroll"><table className="register"><thead><tr><th>No</th><th>Name</th><th className="num">Score</th><th>Result</th></tr></thead><tbody>{d.rows.map((r: Data, i: number) => <tr key={r.enrollment}><td>{i + 1}</td><td>{r.name}</td><td className="num">{r.state === "done" ? `${num(r.score)} of ${num(r.out_of)}` : ""}</td><td>{r.state === "new" ? <span className="quiet">Not taken</span> : r.state === "running" ? "Writing now" : Number(r.score) * 100 >= Number(r.out_of) * x.pass_percent ? <Tag state="done">Passed</Tag> : <Tag state="absent">Failed</Tag>}</td></tr>)}</tbody></table></div>
    </>
  );
}
