"use client";

import { useState } from "react";
import { MoneyChart } from "@/components/money-chart";
import { useSession } from "@/components/session";
import { Field, fromForm, Head, Inputs, Loading, Records, Tabs, toForm, useAction, useUrlState, type FieldSpec } from "@/components/ui";
import { api, birr, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

function Entries({ kind, from, to }: { kind: string; from: string; to: string }) {
  const { has, date } = useSession();
  const { get, set } = useUrlState();
  const list = useApi(`ledger${query({ kind, from, to })}`);
  const categories = useApi(`ledger-categories?kind=${kind}`);
  const { busy, run, note } = useAction();
  const fields: FieldSpec[] = [
    { key: "category", label: "Category", type: "select", options: categories.data ?? [] }, { key: "title", label: "Description" }, { key: "amount", label: "Amount (Birr)", type: "number", step: "0.01" },
    { key: "date", label: "Date", type: "date", value: today() }, { key: "party", label: kind === "expense" ? "Paid to" : "Received from", optional: true }, { key: "reference", label: "Bill or receipt number", optional: true }, { key: "note", label: "Note", optional: true },
  ];
  const [values, setValues] = useState<Data>(null);
  const word = kind === "expense" ? "expense" : "income";
  const sum = (list.data ?? []).filter((r: Data) => !r.voided).reduce((s: number, r: Data) => s + Number(r.amount), 0);
  if (get("edit") === "new" && has("accountant")) {
    const v = values ?? toForm(fields);
    const close = () => { set({ edit: null }); setValues(null); };
    return (
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("ledger", "POST", fromForm(fields, v)); await list.reload(); close(); return "Saved."; }); }}>
        <h2>Add {word}</h2>{note}{categories.data?.length === 0 && <div className="note warn">Add a category first.</div>}
        <div className="form"><Inputs fields={fields} values={v} onChange={setValues} /></div>
        <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Save</button><button type="button" onClick={close}>Cancel</button></div>
      </form>
    );
  }
  return (
    <>
      <div className="head"><p style={{ margin: 0 }}>Total <b>{birr(sum)}</b> Birr{kind === "income" && ". School fees are not in this list."}</p>{has("accountant") && <button className="main-button" onClick={() => set({ edit: "new" })}>Add {word}</button>}</div>
      {note}
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">Nothing recorded in these days.</div> : <div className="scroll"><table><thead><tr><th>Date</th><th>Description</th><th>Category</th><th>{kind === "expense" ? "Paid to" : "Received from"}</th><th className="pay">Birr</th><th aria-label="Actions" /></tr></thead>
        <tbody>{list.data.map((r: Data) => <tr key={r.id} className={r.voided ? "void" : ""}><td>{date(r.date)}</td><td>{r.title}{r.reference && <div className="quiet">{r.reference}</div>}</td><td>{r.category_name}</td><td>{r.party}</td><td className="pay">{birr(r.amount)}</td>
          <td style={{ textDecoration: "none" }}>{r.voided ? `Voided: ${r.void_reason}` : has("accountant") && <button className="plain" disabled={busy} onClick={() => { const reason = (prompt("Why is this entry wrong?") ?? "").trim(); if (reason) run(async () => { await api(`ledger/${r.id}/void`, "POST", { reason }); await list.reload(); return "Voided. It stays in the list but is not counted."; }); }}>Void</button>}</td></tr>)}</tbody></table></div>}
    </>
  );
}

function Report({ from, to }: { from: string; to: string }) {
  const report = useApi(`finance/report${query({ from, to })}`);
  const d = report.data;
  if (!d) return <Loading error={report.error} />;
  const table = (kind: string, title: string) => {
    const rows = d.categories.filter((c: Data) => c.kind === kind);
    return <section className="sheet"><h2>{title}</h2><table><tbody>{kind === "income" && <tr><td>School fees</td><td className="pay">{birr(d.fees)}</td></tr>}{rows.map((c: Data) => <tr key={c.name}><td>{c.name}</td><td className="pay">{birr(c.amount)}</td></tr>)}
      <tr><td><b>Total</b></td><td className="pay"><b>{birr(kind === "income" ? Number(d.fees) + Number(d.income) : d.expense)}</b></td></tr></tbody></table></section>;
  };
  return (
    <>
      <div className="totals"><div><b>{birr(Number(d.fees) + Number(d.income))}</b>Received (Birr)</div><div><b>{birr(d.expense)}</b>Spent (Birr)</div><div><b className={Number(d.net) < 0 ? "fail" : ""}>{birr(d.net)}</b>Difference (Birr)</div></div>
      <div className="columns">{table("income", "Received")}{table("expense", "Spent")}<section className="sheet"><h2>By month</h2><MoneyChart months={d.months} /></section></div>
    </>
  );
}

export default function Finance() {
  const { t, has } = useSession();
  const { get, set } = useUrlState({ tab: "report", from: today().slice(0, 8) + "01", to: today() });
  const tab = get("tab"), from = get("from"), to = get("to");
  return (
    <>
      <Head title={t("Income and expenses")} />
      <Tabs items={[["report", "Summary"], ["income", "Income"], ["expense", "Expenses"], ["categories", "Categories"]]} value={tab} onPick={(k) => set({ tab: k, edit: null })} />
      {tab !== "categories" && !get("edit") && <div className="filters"><Field label="From"><input type="date" value={from} onChange={(e) => set({ from: e.target.value })} /></Field><Field label="To"><input type="date" value={to} onChange={(e) => set({ to: e.target.value })} /></Field></div>}
      {tab === "report" && <Report from={from} to={to} />}
      {(tab === "income" || tab === "expense") && <Entries key={tab} kind={tab} from={from} to={to} />}
      {tab === "categories" && <Records path="ledger-categories" title="Categories" singular="category" editable={has("accountant")} fields={[{ key: "kind", label: "For", type: "select", options: [{ id: "income", name: "Income" }, { id: "expense", name: "Expenses" }] }, { key: "name", label: "Name" }]} columns={[{ label: "For", show: (r) => r.kind_label }, { label: "Name", show: (r) => r.name }]} />}
    </>
  );
}
