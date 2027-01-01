"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Loading, Records, Tag } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";

export default function Courses() {
  const { t, has } = useSession();
  const edit = has("teacher", "director", "principal");
  const grades = useApi(edit ? "grade-levels" : null), subjects = useApi(edit ? "subjects" : null), list = useApi(edit ? null : "courses");
  return (
    <>
      <Head title={t("Online courses")} />
      {edit ? <Records path="courses" title="Courses" singular="course" help="Add the course, open it to write lessons, then publish it."
        fields={[{ key: "title", label: "Title" }, { key: "description", label: "Description", type: "textarea", optional: true }, { key: "grade_level", label: "Grade", type: "select", optional: true, options: grades.data }, { key: "subject", label: "Subject", type: "select", optional: true, options: subjects.data }, { key: "published", label: "Published", type: "checkbox" }]}
        columns={[{ label: "Course", show: (c) => <><Link href={`/courses/${c.id}`}>{c.title}</Link><div className="quiet">{c.description}</div></> }, { label: "For", show: (c) => [c.grade_level_name ?? "All grades", c.subject_name].filter(Boolean).join(", ") }, { label: "Lessons", num: true, show: (c) => c.count }, { label: "Status", show: (c) => <Tag state={c.published ? "published" : "draft"} /> }]} />
        : !list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="panel">There are no courses yet.</div> : <div className="columns">{list.data.map((c: Data) => <section className="panel" key={c.id}><h2>{c.title}</h2><p>{c.description}</p><Link className="button main-button" href={`/courses/${c.id}`}>Open, {c.count} lessons</Link></section>)}</div>}
    </>
  );
}
