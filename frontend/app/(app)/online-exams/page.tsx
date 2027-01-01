"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useClasses } from "@/components/modules";
import { useSession } from "@/components/session";
import { Head, Loading, Records, Tag } from "@/components/ui";
import { num, useApi, type Data } from "@/lib/api";

const moment = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Addis_Ababa" });

function Family() {
  const { has } = useSession();
  const list = useApi("online-exams");
  const [now, setNow] = useState(0);
  useEffect(() => setNow(Date.now()), []);
  if (!list.data) return <Loading error={list.error} />;
  if (!list.data.length) return <div className="panel">There are no online exams now.</div>;
  return <div className="columns">{list.data.map((x: Data) => {
    const open = now >= Date.parse(x.opens) && now < Date.parse(x.closes);
    return <section className="panel" key={x.id}><h2>{x.title}</h2><dl className="facts"><dt>Subject</dt><dd>{x.subject_name}</dd><dt>Open</dt><dd>{moment(x.opens)} to {moment(x.closes)}</dd><dt>Time</dt><dd>{x.minutes} minutes, {x.count} questions</dd></dl>
      {x.results.map((r: Data) => <p key={r.name} style={{ margin: "0.9rem 0 0" }}>{!has("student") && `${r.name}: `}{r.state === "done" ? <Tag state="done">{num(r.score)} of {num(r.out_of)}</Tag> : has("student") && (open || r.state === "running") ? <Link className="button main-button" href={`/online-exams/${x.id}/take`}>{r.state === "running" ? "Continue" : "Start the exam"}</Link> : open ? "Not taken yet" : now < Date.parse(x.opens) ? "Not open yet" : "Closed"}</p>)}</section>;
  })}</div>;
}

export default function OnlineExams() {
  const { t, has } = useSession();
  const classes = useClasses();
  const staff = has("teacher", "admin", "principal", "director", "registrar", "auditor");
  return (
    <>
      <Head title={t("Online exams")}>{has("teacher", "director", "principal") && <Link className="button" href="/questions">Question bank</Link>}</Head>
      {!staff ? <Family /> : <Records path="online-exams" title="Online exams" singular="online exam" editable={has("teacher", "director", "principal")} split help="Add the exam, choose its questions, then publish it."
        fields={[{ key: "title", label: "Title" }, { key: "assignment", label: "Class", type: "select", options: classes.options }, { key: "opens", label: "Opens", type: "datetime-local" }, { key: "closes", label: "Closes", type: "datetime-local" }, { key: "minutes", label: "Time for each student (minutes)", type: "number", step: "1", value: 30 }, { key: "pass_percent", label: "Pass mark (%)", type: "number", step: "1", value: 50 }, { key: "instructions", label: "Instructions", type: "textarea", optional: true }]}
        columns={[{ label: "Exam", show: (x) => <><Link href={`/online-exams/${x.id}`}>{x.title}</Link><div className="quiet">{x.section_label}, {x.subject_name}</div></> }, { label: "Open", show: (x) => <>{moment(x.opens)}<br />to {moment(x.closes)}</> }, { label: "Questions", num: true, show: (x) => x.count }, { label: "Taken", num: true, show: (x) => x.taken }, { label: "Status", show: (x) => <Tag state={x.published ? "published" : "draft"} /> }]} />}
    </>
  );
}
