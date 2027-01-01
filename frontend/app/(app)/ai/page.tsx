"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Field, Head, Loading, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function AiPage() {
  const state = useApi("ai");
  const { busy, run, note } = useAction();
  const [limit, setLimit] = useState<Data>(null);
  const d = state.data;
  useEffect(() => { if (d && limit === null) setLimit(d.monthly_limit); }, [d, limit]);
  if (!d) return <Loading error={state.error} />;
  if (!d.can_edit) return <div className="note warn">The administrator and the principal decide about the AI helper.</div>;
  const save = (body: Data, text: string) => run(async () => { await api("ai", "PUT", body); await state.reload(); return text; });
  return (
    <>
      <Head title="AI helper" note="It writes suggestions. A person reads and changes them, and nothing is saved or sent by itself." />
      {!d.key && <div className="note warn">This server has no AI key yet. The platform administrator (superadmin) enters it on the page AI.</div>}
      {note}
      <section className="panel switch-row"><p><Tag state={d.on && d.key ? "active" : "cancelled"}>{d.on && d.key ? "On" : "Off"}</Tag> {d.on && d.key ? "Staff see the AI boxes on the pages below." : "Nobody sees the AI boxes."}</p>
        <button className={d.on ? "danger" : "main-button"} disabled={busy || (!d.key && !d.on)} onClick={() => confirm(d.on ? "Switch the AI helper off for this school?" : "Switch the AI helper on? Notes, marks without names, and lesson texts then go to the AI service over the internet.") && save({ on: !d.on }, d.on ? "The AI helper is off." : "The AI helper is on.")}>{d.on ? "Switch off" : "Switch on"}</button></section>
      <div className="columns">
        <section className="panel"><h2>This month</h2><p><b>{d.used} of {d.monthly_limit} uses</b></p><div className="meter"><i style={{ width: `${d.monthly_limit ? Math.min(100, (d.used * 100) / d.monthly_limit) : 100}%` }} /></div>
          <dl className="facts" style={{ margin: "1rem 0" }}>{d.kinds.map((k: Data) => [<dt key={k.name}>{k.name}</dt>, <dd key={`${k.name}n`}>{k.count}</dd>])}<dt>Sent and received</dt><dd>{(d.tokens_in + d.tokens_out).toLocaleString("en-GB")} tokens</dd><dt>Model</dt><dd>{d.model}</dd></dl>
          <form className="filters" style={{ margin: 0 }} onSubmit={(e) => { e.preventDefault(); save({ monthly_limit: limit }, "The limit is saved."); }}><Field label="Most uses in one month" help={`The platform allows up to ${d.cap}. Comments for 15 students are one use.`}><input type="number" required min="0" max={d.cap} value={limit ?? ""} onChange={(e) => setLimit(e.target.value)} /></Field><button disabled={busy}>Save limit</button></form></section>
        <section className="panel"><h2>Where it helps</h2><ul className="plain-list"><li><Link href="/messages">Email and SMS</Link> and <Link href="/notices">Notice board</Link>: one note becomes a message in Afaan Oromo, Amharic and English.</li><li><Link href="/results">Results</Link>: the homeroom teacher gets a suggested comment for each student.</li><li><Link href="/questions">Question bank</Link>: multiple choice questions from a topic or a lesson.</li><li><Link href="/website-design">School website</Link>: the design and the texts of the public website, from your own description. AI also writes texts for Pages and News.</li></ul>
          <h2 style={{ marginTop: "1.25rem" }}>What leaves the school</h2><ul className="plain-list"><li>For comments: marks, attendance, conduct and the kind of behaviour record, as “student 1, student 2”. No name, number, phone or birth date.</li><li>For the website: the school profile, the texts of the design and your description.</li><li>For messages and lessons: the text that the staff member writes. Full names of people in the system, phone numbers and email addresses are hidden first. A first name alone, or a name that is not in the system, is not recognised, so leave it out.</li></ul></section>
      </div>
    </>
  );
}
