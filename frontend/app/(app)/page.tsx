"use client";

import Link from "next/link";
import { Icon } from "@/components/icons";
import { MoneyChart } from "@/components/money-chart";
import { Overview } from "@/components/overview";
import { useSession } from "@/components/session";
import { Head, Loading } from "@/components/ui";
import { birr, useApi, words, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const ICONS: Record<string, string> = { fees: "money", leave: "calendar", staff: "badge", students: "people", enquiry: "desk" };
const share = (value: number, total: number) => (total > 0 ? Math.min(100, Math.round((value * 100) / total)) : 0);

function Breakdown({ title, rows, total }: { title: string; rows: Data[]; total: number }) {
  return (
    <section className="panel"><h2>{title}</h2>
      {!rows.length || total <= 0 ? <p className="quiet">Nothing this month yet.</p> : rows.slice(0, 7).map((r) => <div className="meter-row" key={r.name}><div><span>{r.name}</span><b>{birr(r.amount)}</b></div><div className="meter"><i style={{ width: `${share(Number(r.amount), total)}%` }} /></div></div>)}
    </section>
  );
}

export default function Home() {
  const { has } = useSession();
  return has("platform", "officer") ? <Overview /> : <SchoolHome />;
}

function SchoolHome() {
  const { user, t, date, has } = useSession();
  const board = useApi("dashboard");
  const family = has("parent", "student");
  const children = useApi(family ? "portal/children" : null);
  const d = board.data;
  const month = useApi(d?.finance ? "finance/report" : null);
  if (!d) return <Loading error={board.error} />;
  const most = Math.max(1, ...(d.by_grade ?? []).map((g: Data) => g.girls + g.boys));
  const name = new Date(today() + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", timeZone: "UTC" });
  const m = month.data;
  return (
    <>
      <Head title={`${t("Home")}, ${user.name}`} note={date(today())} />
      {!d.year && !family && <div className="note warn">No academic year is active. Open <Link href="/setup?tab=years">Years and terms</Link> to create one and start it.</div>}
      {family && (!children.data ? <Loading error={children.error} /> : (
        <section><div className="people" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(19rem, 1fr))" }}>{children.data.map((c: Data) => (
          <div className="tile" key={c.id}><span className="frame-icon">{c.full_name.split(" ").map((w: string) => w[0]).slice(0, 2).join("")}</span><div><b><Link href={`/family/${c.id}`}>{c.full_name}</Link></b><small>{c.student_no}</small><small>{c.current?.section ?? c.current?.grade ?? "Not enrolled"}</small><Link href={`/family/${c.id}`}>Results</Link> &nbsp; <Link href={`/family/${c.id}?tab=fees`}>Fees</Link></div></div>
        ))}</div>{!children.data.length && <div className="panel">No student is linked to this account. Ask the registrar to link your child.</div>}</section>
      ))}
      {d.cards?.length > 0 && <div className="meters">{d.cards.map((c: Data) => (
        <Link className="meter-card" key={c.label} href={c.link}><div><span className="with-icon" style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}><Icon name={ICONS[c.icon]} />{c.label}</span><b>{c.value}/{c.total}</b></div><div className="meter"><i style={{ width: `${share(c.value, c.total)}%` }} /></div></Link>
      ))}</div>}
      {d.finance && <>
        <div className="two-one"><section className="panel"><h2>Money received and spent, last six months</h2><MoneyChart months={d.finance.months} /></section>
          {m && <Breakdown title={`Received in ${name}`} total={Number(m.fees) + Number(m.income)} rows={[{ name: "School fees", amount: m.fees }, ...m.categories.filter((c: Data) => c.kind === "income")]} />}</div>
        <div className="two-one"><div className="people" style={{ margin: 0 }}>{[["Collected today", d.finance.today, "money"], ["Collected this month", d.finance.month, "money"], ["Unpaid fees", d.finance.unpaid, "file"], ["Overdue fees", d.finance.overdue, "calendar"]].map(([k, v, icon]) => <div className="tile" key={k}><span className="frame-icon"><Icon name={icon} size={26} /></span><div>{k}<b>{birr(v)}</b></div></div>)}</div>
          {m && <Breakdown title={`Spent in ${name}`} total={Number(m.expense)} rows={m.categories.filter((c: Data) => c.kind === "expense")} />}</div>
      </>}
      {d.overview?.length > 0 && <div className="columns" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(15rem, 1fr))", marginBottom: "1.25rem" }}>{d.overview.map((o: Data) => <section className="panel" key={o.title}><h2>{o.title}</h2>{o.rows.map((r: Data) => <div className="meter-row" key={r.label}><div><span>{r.value} {r.label.toLowerCase()}</span><span>{share(r.value, r.total)}%</span></div><div className="meter"><i style={{ width: `${share(r.value, r.total)}%` }} /></div></div>)}</section>)}</div>}
      <div className="columns" style={{ marginBottom: "1.25rem" }}>
        {!family && <section className="panel"><h2>Waiting for you</h2>{d.tasks.length ? <ul className="todo">{d.tasks.map((x: Data) => <li key={x.text}><Link href={x.link}><b>{x.count}</b><span>{x.text}</span></Link></li>)}</ul> : <p>Nothing is waiting.</p>}</section>}
        {d.events?.length > 0 && <section className="panel"><h2>Coming up</h2><dl className="facts">{d.events.map((e: Data) => [<dt key={e.id}>{date(e.start)}</dt>, <dd key={`${e.id}t`}>{e.title}</dd>])}</dl></section>}
        {d.classes && <section className="panel"><h2>My classes</h2><ul className="todo">{d.classes.map((c: Data) => <li key={c.id}><Link href={`/marks?section=${c.section_id}`}><span><strong>{c.section}</strong> {c.subject}</span></Link></li>)}</ul></section>}
        {d.by_grade?.length > 0 && <section className="panel"><h2>Students by grade</h2>
          <div className="bars">{d.by_grade.map((g: Data) => [<span key={`${g.name}n`}>{g.name}</span>, <span key={`${g.name}b`} className="bar" role="img" aria-label={`${g.girls} girls, ${g.boys} boys`}><i style={{ width: `${(g.girls * 100) / most}%` }} /><i style={{ width: `${(g.boys * 100) / most}%` }} /></span>, <span key={`${g.name}t`} className="num">{g.girls + g.boys}</span>])}</div>
          <div className="key"><span>Girls</span><span>Boys</span></div></section>}
        {d.sheets && Object.keys(d.sheets).length > 0 && <section className="panel"><h2>Mark sheets in open terms</h2><dl className="facts">{["draft", "submitted", "reviewed", "approved", "published"].map((s) => [<dt key={s}>{words(s)}</dt>, <dd key={`${s}n`}>{d.sheets[s] ?? 0}</dd>])}</dl></section>}
      </div>
      {(d.people || d.stats?.length > 0) && <div className="people">
        {(d.stats ?? []).filter((s: Data) => s.label !== "Present today").map((s: Data) => <div className="tile" key={s.label}><span className="frame-icon"><Icon name={s.label === "Sections" ? "cap" : "people"} size={26} /></span><div>{s.label}<b>{s.value}</b></div></div>)}
        {(d.people ?? []).map((p: Data) => <Link className="tile" href="/staff" key={p.role}><span className="frame-icon"><Icon name="badge" size={26} /></span><div>{p.label}<b>{p.value}</b></div></Link>)}</div>}
    </>
  );
}
