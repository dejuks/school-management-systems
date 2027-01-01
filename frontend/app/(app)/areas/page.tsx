"use client";

import Link from "next/link";
import { useState } from "react";
import { Field, Head, Loading, Select, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

const EMPTY = { id: 0, kind: "woreda", name: "", parent: "" };

export default function Places() {
  const areas = useApi("areas"), options = useApi("network/options");
  const { busy, run, note } = useAction();
  const [form, setForm] = useState<Data>(EMPTY);
  if (!areas.data || !options.data) return <Loading error={areas.error || options.error} />;
  const under: (string | null)[] = options.data.kinds.find((k: Data) => k.id === form.kind).under;
  const parents = areas.data.filter((a: Data) => under.includes(a.kind)).map((a: Data) => ({ id: a.id, name: `${a.full_name} (${a.kind_label.toLowerCase()})` }));
  const act = (work: () => Promise<string>) => run(async () => { const text = await work(); await areas.reload(); return text; });
  const level = (parent: number | null) => {
    const rows = areas.data.filter((a: Data) => (a.parent ?? null) === parent);
    return rows.length > 0 && <ul className="tree">{rows.map((a: Data) => (
      <li key={a.id}><div className="line"><b>{a.name}</b><span className="quiet">{a.kind_label}{a.schools > 0 && <>, <Link href={`/schools?area=${a.id}`}>{a.schools} {a.schools === 1 ? "school" : "schools"}</Link></>}</span>
        <button className="plain" onClick={() => { setForm({ id: a.id, kind: a.kind, name: a.name, parent: a.parent ?? "" }); window.scrollTo(0, 0); }}>Change</button>
        {!a.schools && !areas.data.some((x: Data) => x.parent === a.id) && <button className="plain" disabled={busy} onClick={() => confirm(`Delete ${a.name}?`) && act(async () => { await api(`areas/${a.id}`, "DELETE"); return "Deleted."; })}>Delete</button>}</div>{level(a.id)}</li>
    ))}</ul>;
  };
  return (
    <>
      <Head title="Places" note="City: region, city, sub-city, woreda. Countryside: region, zone, woreda. Every school belongs to a woreda." />
      <div className="split">
        <form className="panel" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(form.id ? `areas/${form.id}` : "areas", form.id ? "PATCH" : "POST", { kind: form.kind, name: form.name, parent: form.parent || null }); setForm({ ...EMPTY, kind: form.kind, parent: form.parent }); return "Saved."; }); }}>
          <h2>{form.id ? "Change place" : "Add place"}</h2>
          <div className="form">
            <Field label="Type"><Select value={form.kind} disabled={!!form.id} onChange={(v) => setForm({ ...form, kind: v, parent: "" })} options={options.data.kinds} /></Field>
            <Field label="Name"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            {parents.length > 0 && <Field label="Inside"><Select value={form.parent} required={!under.includes(null)} onChange={(v) => setForm({ ...form, parent: v })} empty="Choose" options={parents} /></Field>}
          </div>
          <div className="actions" style={{ marginTop: "1.1rem" }}><button className="main-button" disabled={busy}>Save</button>{form.id > 0 && <button type="button" onClick={() => setForm(EMPTY)}>Cancel</button>}</div>
        </form>
        <section className="panel"><h2>All places</h2>{note}{level(null) || <p>No places yet. Start with the region.</p>}</section>
      </div>
    </>
  );
}
