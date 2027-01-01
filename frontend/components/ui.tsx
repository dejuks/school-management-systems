"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, useApi, words, type Data } from "@/lib/api";
import { Icon } from "./icons";
import { useSession } from "./session";

export function Head({ title, children, note, back }: { title: string; children?: ReactNode; note?: ReactNode; back?: [string, string] }) {
  return (
    <header>
      {back && <Link className="back" href={back[0]}>Back to {back[1]}</Link>}
      <div className="head">
        <div><h1>{title}</h1>{note && <p>{note}</p>}</div>
        {children && <div className="actions">{children}</div>}
      </div>
    </header>
  );
}

export function Field({ label, help, wide, children }: { label: string; help?: string; wide?: boolean; children: ReactNode }) {
  return <label className={wide ? "field wide" : "field"}><span>{label}</span>{children}{help && <small>{help}</small>}</label>;
}

export type Option = { id: string | number; name: string };
export function Select({ value, onChange, options, empty, ...rest }: { value: Data; onChange: (v: string) => void; options: Option[]; empty?: string; required?: boolean; disabled?: boolean; "aria-label"?: string }) {
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...rest}>
      {empty !== undefined && <option value="">{empty}</option>}
      {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
    </select>
  );
}

const GOOD = ["paid", "done", "active", "approved", "published", "enrolled", "promoted", "graduated", "offered", "applied", "present", "open"];
const BAD = ["overdue", "missing", "cancelled", "reversed", "rejected", "repeat", "absent", "withdrawn", "suspended"];
const WARN = ["partly_paid", "partly", "incomplete", "conditional", "pending", "submitted", "waitlisted", "late"];
export function Tag({ state, children }: { state: string; children?: ReactNode }) {
  const tone = GOOD.includes(state) ? "good" : BAD.includes(state) ? "bad" : WARN.includes(state) ? "warn" : "";
  return <span className={`tag ${tone}`}>{children ?? words(state)}</span>;
}

export function Loading({ error }: { error?: string }) {
  return error ? <div className="note bad" role="alert">{error}</div> : <p className="quiet">Loading…</p>;
}

/** Runs an action, blocks double clicks, and keeps one message for the page. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "good" | "bad"; text: string } | null>(null);
  const run = async (work: () => Promise<string | void>) => {
    setBusy(true);
    setMessage(null);
    try {
      const text = await work();
      if (text) setMessage({ tone: "good", text });
      return true;
    } catch (e) {
      setMessage({ tone: "bad", text: (e as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const note = message && <div className={`note ${message.tone}`} role={message.tone === "bad" ? "alert" : "status"}>{message.text}</div>;
  return { busy, run, note, setMessage };
}

/** Values kept in the address, so a filtered list can be reloaded, shared and returned to. */
export function useUrlState(defaults: Record<string, string> = {}) {
  const search = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const get = (key: string) => search.get(key) ?? defaults[key] ?? "";
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(search.toString());
    Object.entries(changes).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    router.replace(`${path}${next.size ? `?${next}` : ""}`, { scroll: false });
  };
  return { get, set };
}

/** The year, term and section pickers used on most academic pages. */
export function useClassPicker({ term = false, mine = false }: { term?: boolean; mine?: boolean } = {}) {
  const { years, has } = useSession();
  const { get, set } = useUrlState();
  const year = years.find((y) => String(y.id) === get("year")) ?? years.find((y) => y.status === "active") ?? years[0];
  const onlyMine = mine && !has("principal", "director", "registrar", "admin", "auditor");
  const sections = useApi(year ? `sections?year=${year.id}${onlyMine ? "&mine=1" : ""}` : null);
  const terms: Data[] = year?.terms ?? [];
  const now = new Date().toISOString().slice(0, 10);
  const current = terms.find((x) => String(x.id) === get("term")) ?? terms.find((x) => x.start_date <= now && now <= x.end_date) ?? terms[0];
  const section = sections.data?.find((s: Data) => String(s.id) === get("section")) ?? sections.data?.[0];
  const picker = (
    <>
      <Field label="Academic year">
        <Select value={year?.id} onChange={(v) => set({ year: v, term: null, section: null })} options={years} />
      </Field>
      {term && <Field label="Term"><Select value={current?.id} onChange={(v) => set({ term: v })} options={terms} /></Field>}
      <Field label="Section">
        <Select value={section?.id} onChange={(v) => set({ section: v })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} />
      </Field>
    </>
  );
  return { year, term: current, section, picker, ready: !!sections.data, none: sections.data && !sections.data.length };
}

export type FieldSpec = {
  key: string;
  label: string;
  type?: "text" | "number" | "date" | "time" | "checkbox" | "select" | "multi" | "textarea" | "email" | "url" | "student" | "datetime-local";
  options?: Option[];
  help?: string;
  optional?: boolean;
  value?: Data;
  step?: string;
  wide?: boolean;
};

export function toForm(fields: FieldSpec[], row?: Data) {
  return Object.fromEntries(fields.map((f) => [f.key, (f.type === "datetime-local" ? row?.[f.key]?.slice(0, 16) : row?.[f.key]) ?? f.value ?? (f.type === "checkbox" ? false : f.type === "multi" ? [] : "")]));
}

export function fromForm(fields: FieldSpec[], values: Data) {
  // Empty numbers, dates and choices are sent as null; empty text stays text.
  return Object.fromEntries(fields.map((f) => {
    const v = values[f.key];
    return [f.key, v === "" && ["number", "date", "time", "select", "student", "datetime-local"].includes(f.type ?? "text") ? null : v];
  }));
}

export function Inputs({ fields, values, onChange, row }: { fields: FieldSpec[]; values: Data; onChange: (v: Data) => void; row?: Data }) {
  const set = (key: string, value: Data) => onChange({ ...values, [key]: value });
  return fields.map((f) => {
    if (f.type === "checkbox")
      return (
        <label className="field" key={f.key}><span>&nbsp;</span>
          <span className="check" style={{ fontWeight: 400 }}><input type="checkbox" checked={!!values[f.key]} onChange={(e) => set(f.key, e.target.checked)} />{f.label}</span>
          {f.help && <small>{f.help}</small>}
        </label>
      );
    if (f.type === "multi")
      return (
        <div className="field wide" key={f.key} role="group" aria-label={f.label}><span>{f.label}</span>{f.help && <small>{f.help}</small>}
          <div className="actions" style={{ gap: "0.25rem 1.25rem" }}>
            {f.options?.map((o) => (
              <label className="check" key={o.id}><input type="checkbox" checked={values[f.key].includes(o.id)}
                onChange={(e) => set(f.key, e.target.checked ? [...values[f.key], o.id] : values[f.key].filter((x: Data) => x !== o.id))} />{o.name}</label>
            ))}
          </div>
        </div>
      );
    if (f.type === "student") return <StudentField key={f.key} label={f.label} value={values[f.key]} name={row?.[`${f.key}_name`]} onChange={(v) => set(f.key, v)} />;
    const shared = { value: values[f.key] ?? "", required: !f.optional };
    return (
      <Field key={f.key} label={f.optional ? `${f.label} (optional)` : f.label} help={f.help} wide={f.wide || f.type === "textarea"}>
        {f.type === "select" ? <Select {...shared} onChange={(v) => set(f.key, v)} options={f.options ?? []} empty={f.optional ? "None" : "Choose"} />
          : f.type === "textarea" ? <textarea {...shared} onChange={(e) => set(f.key, e.target.value)} />
          : <input {...shared} type={f.type ?? "text"} step={f.type === "number" ? f.step ?? "any" : undefined} onChange={(e) => set(f.key, e.target.value)} />}
      </Field>
    );
  });
}

export type Column = { label: string; show: (row: Data) => ReactNode; num?: boolean };

/** Downloads what a table shows, as CSV that Excel opens. */
export function tableToCsv(table: HTMLTableElement | null, name: string) {
  if (!table) return;
  const rows = [...table.rows].map((r) => [...r.cells].filter((c) => !c.hasAttribute("data-skip")).map((c) => {
    const text = c.innerText.replace(/\s+/g, " ").trim();
    return `"${(/^[=+\-@]/.test(text) && isNaN(Number(text)) ? "'" + text : text).replace(/"/g, '""')}"`;
  }).join(","));
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff" + rows.join("\r\n")], { type: "text/csv" }));
  link.download = `${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}

const PAGE = 50;

/** A list with its form. Short forms sit beside the list; long ones open as their own page (?edit=…). */
export function Records({ path, params = "", title, singular, fields, columns, editable = true, help, extra, prepare, slot = "edit", onSaved, assist, change = true, remove = true, version = 0, split }: {
  assist?: (values: Data, set: (values: Data) => void) => ReactNode; change?: boolean; remove?: boolean; version?: number; slot?: string; onSaved?: () => Promise<void>; path: string; params?: string; title: string; singular: string; fields: FieldSpec[]; columns: Column[];
  editable?: boolean; help?: ReactNode; extra?: ReactNode; prepare?: (values: Data) => Data; split?: boolean;
}) {
  const { get, set } = useUrlState();
  const list = useApi(path + params);
  const reload = list.reload;
  useEffect(() => { if (version) reload(); }, [version, reload]);
  const { busy, run, note, setMessage } = useAction();
  const beside = split ?? (fields.length <= 7 && !fields.some((f) => f.type === "multi"));
  const edit = get(slot) || (beside && editable ? "new" : "");
  const row = edit && edit !== "new" ? list.data?.find((r: Data) => String(r.id) === edit) : undefined;
  const [values, setValues] = useState<Data>(null);
  const [find, setFind] = useState("");
  const [page, setPage] = useState(1);
  const [round, setRound] = useState(0);
  const table = useRef<HTMLTableElement>(null);
  const filled = fields.every((f) => (f.type !== "select" && f.type !== "multi" ? true : !!f.options));
  useEffect(() => {
    setValues(edit && filled && (edit === "new" || row) ? toForm(fields, row) : null);
  }, [edit, row?.id, filled, round]);

  const close = () => { set({ [slot]: null }); setRound((n) => n + 1); };
  const erase = (r: Data) => confirm(`Delete this ${singular}? This cannot be undone.`) && run(async () => {
    await api(`${path}/${r.id}`, "DELETE");
    await list.reload();
    await onSaved?.();
    close();
    return "Deleted.";
  });
  const form = editable && edit && (!values ? <div className="panel"><Loading error={list.error} /></div> : (
    <form className="panel" onSubmit={(e) => {
      e.preventDefault();
      run(async () => {
        const body = { ...fromForm(fields, values), ...(prepare?.(values) ?? {}) };
        await api(row ? `${path}/${row.id}` : path, row ? "PATCH" : "POST", body);
        await list.reload();
        await onSaved?.();
        close();
        return "Saved.";
      });
    }}>
      <h2>{row ? `Change ${singular}` : `Add ${singular}`}</h2>
      {!beside && note}
      {assist?.(values, setValues)}
      <div className="form"><Inputs fields={fields} values={values} onChange={setValues} row={row} /></div>
      <div className="actions" style={{ marginTop: "1.1rem" }}>
        <button className="main-button" disabled={busy}>Save</button>
        {(row || !beside) && <button type="button" onClick={() => { close(); setMessage(null); }}>Cancel</button>}
        {row && remove && !beside && <button type="button" className="danger" disabled={busy} onClick={() => erase(row)}>Delete</button>}
      </div>
    </form>
  ));
  if (form && !beside) return form;

  const text = find.trim().toLowerCase();
  const rows: Data[] = (list.data ?? []).filter((r: Data) => !text || Object.values(r).some((v) => typeof v === "string" && v.toLowerCase().includes(text)));
  const pages = Math.max(1, Math.ceil(rows.length / PAGE)), at = Math.min(page, pages);
  const canChange = editable && change, canRemove = editable && remove && beside;
  const shown = (
    <section className="panel">
      <h2>{title}</h2>
      {help && <p className="quiet">{help}</p>}
      <div className="tools">
        <input type="search" aria-label="Search this list" placeholder="Search" value={find} onChange={(e) => { setFind(e.target.value); setPage(1); }} />
        <span className="actions">{extra}<button type="button" className="small-button" onClick={() => tableToCsv(table.current, title)}>Excel (CSV)</button><button type="button" className="small-button" onClick={() => window.print()}>Print</button>
          {editable && !beside && <button className="main-button" onClick={() => set({ [slot]: "new" })}>Add {singular}</button>}</span>
      </div>
      {note}
      {!list.data ? <Loading error={list.error} /> : !rows.length ? <p>{text ? "Nothing matches your search." : `Nothing here yet.${editable ? ` Add the first ${singular}.` : ""}`}</p> : (
        <>
          <div className="scroll"><table ref={table}>
            <thead><tr>{columns.map((c) => <th key={c.label} className={c.num ? "num" : ""}>{c.label}</th>)}{(canChange || canRemove) && <th data-skip className="right">Action</th>}</tr></thead>
            <tbody>{rows.slice((at - 1) * PAGE, at * PAGE).map((r: Data) => (
              <tr key={r.id}>{columns.map((c) => <td key={c.label} className={c.num ? "num" : ""}>{c.show(r)}</td>)}
                {(canChange || canRemove) && <td data-skip><div className="row-actions">
                  {canChange && <button type="button" aria-label={`Change ${singular}`} title="Change" onClick={() => { set({ [slot]: String(r.id) }); setMessage(null); if (beside) window.scrollTo({ top: 0 }); }}><Icon name="edit" size={15} /></button>}
                  {canRemove && <button type="button" className="danger" aria-label={`Delete ${singular}`} title="Delete" disabled={busy} onClick={() => erase(r)}><Icon name="close" size={15} /></button>}</div></td>}</tr>
            ))}</tbody>
          </table></div>
          <div className="tools" style={{ margin: 0 }}><span className="quiet">{rows.length} in the list</span>{pages > 1 && <Pager page={at} count={rows.length} onPage={(p) => setPage(Number(p))} />}</div>
        </>
      )}
    </section>
  );
  return form ? <div className="split">{form}{shown}</div> : shown;
}

/** One-time passwords. They are shown once and never stored. */
export function Logins({ logins }: { logins: Data[] }) {
  if (!logins?.length) return null;
  return (
    <div className="note good" role="status">
      <p><b>Give these sign-in details to each person now.</b> The passwords are shown only once. Each person chooses a new password at the first sign-in.</p>
      <table><thead><tr><th>Name</th><th>Username</th><th>Temporary password</th></tr></thead>
        <tbody>{logins.map((l) => <tr key={l.username}><td>{l.name}</td><td>{l.username}</td><td><b>{l.password}</b></td></tr>)}</tbody></table>
    </div>
  );
}

export function Pager({ page, count, size = 50, onPage }: { page: number; count: number; size?: number; onPage: (p: string) => void }) {
  if (count <= size) return null;
  const pages = Math.ceil(count / size);
  return (
    <div className="actions">
      <button disabled={page <= 1} onClick={() => onPage(String(page - 1))}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button disabled={page >= pages} onClick={() => onPage(String(page + 1))}>Next</button>
    </div>
  );
}

/** A chosen student, found by name or number. */
export function StudentSearch({ onPick, label = "Student name or number" }: { onPick: (s: Data) => void; label?: string }) {
  const [text, setText] = useState("");
  const [wait, setWait] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setWait(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const found = useApi(wait.length > 1 ? `lookup/students?q=${encodeURIComponent(wait)}` : null);
  return (
    <div>
      <Field label={label}><input type="search" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      {found.error && <div className="note bad" role="alert">{found.error}</div>}
      {found.data && <ul className="todo" aria-live="polite">{found.data.map((s: Data) => (
        <li key={s.id}><button type="button" className="plain" onClick={() => { onPick(s); setText(""); setWait(""); }}>{s.name}</button> <span className="quiet">{s.student_no}, {s.class ?? "not enrolled"}</span></li>
      ))}{!found.data.length && <li>No student matches.</li>}</ul>}
    </div>
  );
}

function StudentField({ label, value, name, onChange }: { label: string; value: Data; name?: string; onChange: (v: Data) => void }) {
  const [picked, setPicked] = useState("");
  if (!value) return <StudentSearch label={`${label}: name or number`} onPick={(s) => { setPicked(`${s.name}, ${s.class ?? s.student_no}`); onChange(s.id); }} />;
  return <div className="field"><span>{label}</span><div>{picked || name} <button type="button" className="plain" onClick={() => onChange("")}>Change</button></div></div>;
}

export function Tabs({ items, value, onPick }: { items: string[][]; value: string; onPick: (k: string) => void }) {
  return <div className="tabs">{items.map(([k, v]) => <button key={k} type="button" aria-pressed={k === value} onClick={() => onPick(k)}>{v}</button>)}</div>;
}
