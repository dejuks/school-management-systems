"use client";

import Link from "next/link";
import { useApi, type Data } from "@/lib/api";
import { Icon } from "./icons";
import { useSession } from "./session";
import { Head, Loading, Tag, useUrlState } from "./ui";

const many = (n: number) => n.toLocaleString("en-US");
const share = (value: number, total: number) => (total ? Math.round((value * 100) / total) : 0);

function Split({ girls, boys, most }: { girls: number; boys: number; most: number }) {
  return <span className="bar" role="img" aria-label={`${girls} girls, ${boys} boys`}><i style={{ width: `${(girls * 100) / most}%` }} /><i style={{ width: `${(boys * 100) / most}%` }} /></span>;
}

export function Overview() {
  const { user } = useSession();
  const { get, set } = useUrlState();
  const area = get("area");
  const page = useApi(`network${area ? `?area=${area}` : ""}`);
  const d = page.data;
  if (!d) return <Loading error={page.error} />;
  const t = d.totals, root = user.roles.includes("platform");
  const mostGrade = Math.max(1, ...d.grades.map((g: Data) => g.girls + g.boys));
  return (
    <>
      <Head title={d.area ? `${d.area.name}, ${d.area.kind.toLowerCase()}` : "All schools"} note="Numbers of the school year that is running now. Student names stay with each school.">
        {root && <Link className="button main-button" href="/schools/new">Add school</Link>}
      </Head>
      {(d.chain.length > 1 || (d.area && root)) && <nav className="tabs" aria-label="Place">{root && <button onClick={() => set({ area: null })}>Everywhere</button>}{d.chain.map((a: Data) => <button key={a.id} aria-pressed={a.id === d.area?.id} onClick={() => set({ area: String(a.id) })}>{a.name}</button>)}</nav>}
      {d.without_place > 0 && !d.area && <div className="note warn">{d.without_place} {d.without_place === 1 ? "school has" : "schools have"} no woreda yet. Open the school and choose its place.</div>}
      <div className="people">{[["Schools", t.schools, "cap"], ["Students", t.students, "people"], ["Girls", t.girls, "people"], ["Boys", t.boys, "people"], ["Teachers", t.teachers, "badge"], ["Sections", t.sections, "grid"]].map(([k, v, icon]) => <div className="tile" key={k}><span className="frame-icon"><Icon name={icon as string} size={26} /></span><div>{k}<b>{many(v as number)}</b></div></div>)}</div>
      <div className="columns" style={{ marginBottom: "1.25rem" }}>
        {d.below.length > 0 && <section className="panel"><h2>{d.area ? `Inside ${d.area.name}` : "Places"}</h2><div className="scroll"><table><thead><tr><th>Place</th><th className="num">Schools</th><th className="num">Girls</th><th className="num">Boys</th><th className="num">Students</th></tr></thead>
          <tbody>{d.below.map((a: Data) => <tr key={a.id}><td><button className="plain" onClick={() => set({ area: String(a.id) })}>{a.name}</button> <span className="quiet">{a.kind}</span></td><td className="num">{a.schools}</td><td className="num">{many(a.girls)}</td><td className="num">{many(a.boys)}</td><td className="num"><b>{many(a.students)}</b></td></tr>)}</tbody></table></div></section>}
        <section className="panel"><h2>Levels</h2>{d.stages.map((s: Data) => <div className="meter-row" key={s.label}><div><span>{s.label} <span className="quiet">({s.schools} {s.schools === 1 ? "school" : "schools"})</span></span><b>{many(s.girls + s.boys)}</b></div><div className="meter"><i style={{ width: `${share(s.girls + s.boys, t.students)}%` }} /></div></div>)}</section>
        <section className="panel"><h2>Who owns the schools</h2>{d.ownership.map((o: Data) => <div className="meter-row" key={o.key}><div><span>{o.label} <span className="quiet">({o.schools} {o.schools === 1 ? "school" : "schools"})</span></span><b>{many(o.students)}</b></div><div className="meter"><i style={{ width: `${share(o.students, t.students)}%` }} /></div></div>)}
          <h2 style={{ marginTop: "1.25rem" }}>City and rural</h2>{d.setting.map((o: Data) => <div className="meter-row" key={o.label}><div><span>{o.label} <span className="quiet">({o.schools} {o.schools === 1 ? "school" : "schools"})</span></span><b>{many(o.students)}</b></div><div className="meter"><i style={{ width: `${share(o.students, t.students)}%` }} /></div></div>)}</section>
        {d.grades.length > 0 && <section className="panel"><h2>Students by grade</h2><div className="bars">{d.grades.map((g: Data) => [<span key={`${g.name}n`}>{g.name}</span>, <Split key={`${g.name}b`} girls={g.girls} boys={g.boys} most={mostGrade} />, <span key={`${g.name}t`} className="num">{many(g.girls + g.boys)}</span>])}</div><div className="key"><span>Girls</span><span>Boys</span></div></section>}
      </div>
      <ExamTable exams={d.exams} />
      <section className="panel"><h2>Schools</h2><SchoolTable schools={d.schools} /></section>
    </>
  );
}

export function ExamTable({ exams }: { exams: Data[] }) {
  if (!exams.length) return null;
  return (
    <section className="panel"><h2>Public exams</h2><div className="scroll"><table><thead><tr><th>Exam</th><th className="num">Candidates</th><th className="num">With a result</th><th className="num">Passed</th><th className="num">Pass rate</th><th className="num">To university</th></tr></thead>
      <tbody>{exams.map((e) => <tr key={e.id}><td><b>{e.name}</b></td><td className="num">{many(e.candidates)}</td><td className="num">{many(e.sat)}</td><td className="num">{many(e.passed)}</td><td className="num"><b>{e.percent !== null ? `${e.percent}%` : "–"}</b></td><td className="num">{e.grade === 12 ? many(e.university) : ""}</td></tr>)}</tbody></table></div></section>
  );
}

export function SchoolTable({ schools }: { schools: Data[] }) {
  if (!schools.length) return <p>No school here yet.</p>;
  return (
    <div className="scroll" style={{ marginBottom: 0 }}><table><thead><tr><th>School</th><th>Place</th><th>Levels</th><th>Owner</th><th className="num">Girls</th><th className="num">Boys</th><th className="num">Students</th><th className="num">Teachers</th></tr></thead>
      <tbody>{schools.map((s) => <tr key={s.id}><td><Link href={`/schools/${s.id}`}><b>{s.name}</b></Link> {!s.active && <Tag state="suspended">Closed</Tag>}<div className="quiet">{s.code}</div></td><td>{s.place || <span className="fail">Not set</span>}</td><td>{s.levels}</td><td>{s.ownership_label}</td><td className="num">{many(s.girls)}</td><td className="num">{many(s.boys)}</td><td className="num"><b>{many(s.students)}</b></td><td className="num">{s.teachers}</td></tr>)}</tbody></table></div>
  );
}
