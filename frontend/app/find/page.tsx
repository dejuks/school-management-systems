"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Mark } from "@/components/school-bits";
import { Field, Loading } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";
import { lastTheme, showTheme } from "@/lib/themes";

/** Every school, for parents who look for a place. */
export default function FindSchool() {
  const list = useApi("public/schools");
  const [text, setText] = useState("");
  useEffect(() => showTheme(lastTheme()), []);
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  const rows = (list.data ?? []).filter((s: Data) => words.every((w) => `${s.name} ${s.place} ${s.levels} ${s.ownership}`.toLowerCase().includes(w)));
  return (
    <div className="public" style={{ maxWidth: "72rem" }}>
      <Link className="back" href="/login">Back to sign in</Link>
      <h1 style={{ marginBottom: "1rem" }}>Find a school</h1>
      <Field label="Name, place, grade or owner"><input type="search" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      {!list.data ? <Loading error={list.error} /> : <div className="cards" style={{ marginTop: "1.25rem" }}>{rows.map((s: Data) => (
        <div className="school-card" key={s.code}><Mark school={s} /><div><b>{s.name}</b><div>{s.levels}</div><div className="quiet">{[s.ownership, s.place].filter(Boolean).join(", ")}</div>
          <div className="actions" style={{ marginTop: "0.5rem" }}>{s.website && <Link href={`/site?school=${s.code}`}>Website</Link>}{s.open && <Link href={`/apply?school=${s.code}`}>Apply for a place</Link>}</div></div></div>
      ))}{!rows.length && <p>No school matches.</p>}</div>}
    </div>
  );
}
