"use client";

import { useEffect, useRef, useState } from "react";
import { useSession } from "@/components/session";
import { Head, Loading, useAction, useUrlState } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function Chat() {
  const { t } = useSession();
  const { get, set } = useUrlState();
  const people = useApi("chat"), talk = useApi(get("with") ? `chat?with=${get("with")}` : null);
  const [text, setText] = useState(""), [find, setFind] = useState("");
  const { busy, run, note } = useAction();
  const end = useRef<HTMLDivElement>(null);
  const reloadTalk = talk.reload, reloadPeople = people.reload, count = talk.data?.messages.length;
  useEffect(() => { const timer = setInterval(() => { reloadTalk(); reloadPeople(); }, 8000); return () => clearInterval(timer); }, [reloadTalk, reloadPeople]);
  useEffect(() => { end.current?.scrollTo(0, end.current.scrollHeight); }, [count, get("with")]);
  const rows = (people.data ?? []).filter((p: Data) => p.name.toLowerCase().includes(find.toLowerCase()));
  return (
    <>
      <Head title={t("Chat")} note="Staff can write to each other and to parents. Students do not have chat." />
      <div className="chat">
        <section className="panel" style={{ padding: 0 }}><div style={{ padding: "0.7rem" }}><input type="search" aria-label="Find a person" placeholder="Find a person" value={find} onChange={(e) => setFind(e.target.value)} style={{ width: "100%" }} /></div>
          {!people.data ? <Loading error={people.error} /> : <div className="list">{rows.slice(0, 100).map((p: Data) => <button key={p.id} aria-pressed={String(p.id) === get("with")} onClick={() => set({ with: String(p.id) })}><span><b>{p.name}</b><span className="quiet" style={{ display: "block", fontSize: "0.9rem" }}>{p.role}</span></span>{p.unread > 0 && <span className="count" style={{ alignSelf: "center" }}>{p.unread}</span>}</button>)}</div>}</section>
        <section className="panel">{!get("with") ? <p>Choose a person to read or write.</p> : !talk.data ? <Loading error={talk.error} /> : <><h2>{talk.data.name}</h2>{note}
          <div className="talk" ref={end} aria-live="polite">{talk.data.messages.map((m: Data) => <div key={m.id} className={m.mine ? "mine" : ""}>{m.text}<small>{new Date(m.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</small></div>)}{!talk.data.messages.length && <p className="quiet">No messages yet.</p>}</div>
          {talk.data.can_write ? <form style={{ display: "flex", gap: "0.5rem" }} onSubmit={(e) => { e.preventDefault(); if (text.trim()) run(async () => { await api("chat", "POST", { to: get("with"), text }); setText(""); await talk.reload(); }); }}><input aria-label="Message" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} style={{ flex: 1, minWidth: 0 }} /><button className="main-button" disabled={busy}>Send</button></form> : <p className="quiet">You can read this conversation, but you can no longer write here.</p>}</>}</section>
      </div>
    </>
  );
}
