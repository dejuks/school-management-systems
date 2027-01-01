"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Loading, Tag } from "@/components/ui";
import { num, useApi, type Data } from "@/lib/api";

export default function PublicExams() {
  const { has, date } = useSession();
  const list = useApi("public-exams");
  const above = has("platform", "officer");
  return (
    <>
      <Head title="Grade 6, 8 and 12 exams" note={above ? "The platform sets each exam once. Schools register their students and enter the results." : "Register your students, then enter the results when that step is open."}>
        {has("platform") && <Link className="button main-button" href="/public-exams/new">Add exam</Link>}</Head>
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="panel">{above ? "No exam yet." : "The platform administrator has not set an exam for your school yet."}</div> : (
        <div className="scroll"><table><thead><tr><th>Exam</th><th>Dates</th><th>Step now</th><th className="num">Pass mark</th><th className="num">Candidates</th><th className="num">Passed</th><th className="num">Pass rate</th>{has("platform") && <th />}</tr></thead>
          <tbody>{list.data.map((e: Data) => <tr key={e.id}><td>{above ? <b>{e.name}</b> : <Link href={`/public-exams/${e.id}`}><b>{e.name}</b></Link>}{e.area_name && <div className="quiet">{e.area_name}</div>}</td><td>{e.starts ? `${date(e.starts)} – ${date(e.ends)}` : "Not set"}</td><td><Tag state={e.state === "closed" ? "closed" : "open"}>{e.state_label}</Tag></td><td className="num">{num(e.pass_percent)}%</td>
            <td className="num">{e.summary?.candidates ?? 0}</td><td className="num">{e.summary?.passed ?? 0}</td><td className="num"><b>{e.summary?.percent !== null && e.summary?.percent !== undefined ? `${e.summary.percent}%` : "–"}</b></td>{has("platform") && <td><Link href={`/public-exams/${e.id}/edit`}>Change</Link></td>}</tr>)}</tbody></table></div>
      )}
    </>
  );
}
