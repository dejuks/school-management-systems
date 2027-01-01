"use client";

import Link from "next/link";
import { Field, Head, Loading, Select, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

const WORDS: Record<string, string> = { done: "Done", part: "Started", todo: "To do" };

/** The whole school year in order. The system reads its own records, so nobody ticks boxes. */
export default function YearSteps() {
  const { get, set } = useUrlState();
  const list = useApi(`year-steps${query({ year: get("year") })}`);
  const d = list.data;
  if (!d) return <Loading error={list.error} />;
  return (
    <>
      <Head title="School year, step by step" note={d.year ? `${d.done} of ${d.total} steps are done. The system checks each step in the records.` : undefined} />
      {d.years?.length > 1 && <div className="filters"><Field label="Academic year"><Select value={d.year.id} onChange={(v) => set({ year: v })} options={d.years} /></Field></div>}
      {d.groups.map((g: Data) => (
        <section className="panel" key={g.title}><h2>{g.title}</h2><ol className="checks">{g.steps.map((s: Data) => (
          <li key={s.title} className={`is-${s.state} ${s.next ? "next" : ""}`}><span className="mark-state">{WORDS[s.state]}</span><div><Link href={s.link}><b>{s.title}</b></Link><p>{s.now}</p></div><span className="quiet">{s.who}</span></li>))}</ol></section>))}
    </>
  );
}
