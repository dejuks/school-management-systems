"use client";

import Link from "next/link";
import { useState } from "react";
import { Field, Head, Loading, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

/** The superadmin connects the AI once for all schools. Each school then decides for itself. */
export default function AiPlatform() {
  const state = useApi("ai/platform");
  const { busy, run, note } = useAction();
  const [key, setKey] = useState("");
  const d = state.data;
  if (!d) return <Loading error={state.error} />;
  const save = (value: string, text: string) => run(async () => { await api("ai/platform", "PUT", { key: value }); setKey(""); await state.reload(); return text; });
  return (
    <>
      <Head title="AI" note="Connect the AI once for all schools. Every school then switches it on for itself and sets its own limit." />
      {note}
      <div className="columns">
        <section className="panel"><h2>Key of the AI service</h2><p><Tag state={d.key ? "active" : "missing"}>{d.key ? "Key is saved" : "No key yet"}</Tag> Model: {d.model}</p>
          {d.from_file ? <p className="quiet">The key is set in backend/.env. Change it there and start the system again.</p> : <form className="form" style={{ gridTemplateColumns: "minmax(0, 1fr)" }} onSubmit={(e) => { e.preventDefault(); save(key, "Saved. Now test the connection."); }}>
            <Field label={d.key ? "New key" : "Key"} help="It starts with sk-ant-. It is kept on this server, and nobody can see it here again."><input type="password" autoComplete="off" spellCheck={false} required value={key} onChange={(e) => setKey(e.target.value)} /></Field>
            <div className="actions"><button className="main-button" disabled={busy || !key.trim()}>Save key</button>{d.key && <button type="button" className="danger" disabled={busy} onClick={() => confirm("Remove the key? The AI then stops in every school.") && save("", "The key is removed.")}>Remove key</button>}</div></form>}
          {d.key && <p style={{ margin: "1rem 0 0" }}><button type="button" disabled={busy} onClick={() => run(async () => { const r = await api("ai/platform", "POST", {}); if (!r.ok) throw new Error(r.message); return r.message; })}>{busy ? "Testing…" : "Test the connection"}</button></p>}</section>
        <section className="panel"><h2>How to get a key</h2><ol className="plain-list"><li>Open <a href="https://platform.claude.com" target="_blank" rel="noreferrer">platform.claude.com</a> and make an account for your company.</li><li>Add credit, and set a spending limit for the month.</li><li>Make an API key and copy it.</li><li>Paste it here, save, and test the connection.</li><li>Each school administrator opens Website, Design, and presses Switch the AI helper on.</li></ol><p className="quiet" style={{ marginTop: "1rem" }}>The account pays for the uses of all schools. Never send the key in a chat or an email.</p></section>
      </div>
      <section className="panel" style={{ marginTop: "1.25rem" }}><h2>Use in this month</h2><div className="scroll"><table><thead><tr><th>School</th><th>AI helper</th><th className="num">Uses</th><th className="num">Tokens</th></tr></thead><tbody>{d.schools.map((s: Data) => <tr key={s.id}><td><Link href={`/schools/${s.id}`}>{s.name}</Link> <span className="quiet">{s.code}</span></td><td><Tag state={s.on ? "active" : "cancelled"}>{s.on ? "On" : "Off"}</Tag></td><td className="num">{s.used}</td><td className="num">{s.tokens.toLocaleString("en-GB")}</td></tr>)}</tbody></table></div></section>
    </>
  );
}
