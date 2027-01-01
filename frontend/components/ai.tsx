"use client";

import { useState } from "react";
import { api, useApi, type Data } from "@/lib/api";
import { Field, Select, useAction } from "./ui";

export const LANGUAGES = [{ id: "om", name: "Afaan Oromo" }, { id: "am", name: "Amharic" }, { id: "en", name: "English" }];

/** Whether the AI helper can be used now. Where it cannot, its boxes are simply not there. */
export function useAi() {
  const state = useApi("ai");
  return !!state.data?.ready;
}

/** One short note becomes a message in the languages of the parents. A person reads it, then puts it in the form. */
/** On the website pages the AI box is always there. When it cannot work yet, it says what is missing and who can do it. */
function AiMissing({ state, reload }: { state: Data; reload: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  if (!state.key) return <p>The AI is not connected yet. The platform administrator (<b>superadmin</b>) signs in, opens the page <b>AI</b> in the menu and enters the key once for all schools. Then this box is ready.</p>;
  if (!state.on) return <><p>The AI helper is off in your school. Your description, the school profile and the texts of the design go to the AI service over the internet.</p>{state.can_edit ? <div><button type="button" className="main-button" disabled={busy} onClick={() => run(async () => { await api("ai", "PUT", { on: true }); await reload(); })}>Switch the AI helper on</button></div> : <p>The administrator can switch it on.</p>}{note}</>;
  return <p>The AI uses of this month are used up. The administrator can raise the limit on the page AI helper.</p>;
}

export function AiWriter({ form, onUse, current }: { form: "sms" | "notice" | "web"; onUse: (text: string, title: string) => void; current: string }) {
  const state = useApi("ai"), ready = !!state.data?.ready, web = form === "web";
  const { busy, run, note: info } = useAction();
  const [open, setOpen] = useState(false), [note, setNote] = useState(""), [languages, setLanguages] = useState(web ? ["en"] : ["om", "am"]), [made, setMade] = useState<Data[]>([]);
  if (!state.data || (!ready && !web)) return null;
  return (
    <div className="ai-box"><button type="button" className="ai-open" aria-expanded={open} onClick={() => setOpen(!open)}>Write it with AI</button>
      {open && !ready && <div className="ai-in"><AiMissing state={state.data} reload={state.reload} /></div>}
      {open && ready && <div className="ai-in">
        <Field label={web ? "What should the text say?" : "What should parents know?"} help="Write only the facts, in any language. Leave names and phone numbers out when you can: full names and numbers that the system knows are hidden from the AI."><textarea rows={3} maxLength={1500} value={note} onChange={(e) => setNote(e.target.value)} placeholder={web ? "Our library has new books in three languages. Students borrow them every Friday" : "Parents' meeting on 12 January at 9, in the school hall"} /></Field>
        <div className="actions">{LANGUAGES.map((l) => <label className="check" key={l.id}><input type="checkbox" checked={languages.includes(l.id)} onChange={(e) => setLanguages(e.target.checked ? [...languages, l.id] : languages.filter((x) => x !== l.id))} />{l.name}</label>)}
          <button type="button" disabled={busy || note.trim().length < 5 || !languages.length} onClick={() => run(async () => { setMade((await api("ai/message", "POST", { note, languages, form })).versions); })}>{busy ? "Writing…" : made.length ? "Write again" : "Write"}</button></div>
        {info}
        {made.map((v, i) => <div className="ai-made" key={v.language}><b>{v.name}{v.parts && <small> {v.parts} SMS</small>}</b>{v.title && <p><b>{v.title}</b></p>}
          <textarea aria-label={`Text in ${v.name}`} rows={form === "sms" ? 3 : 6} value={v.text} onChange={(e) => setMade(made.map((x, j) => (i === j ? { ...x, text: e.target.value } : x)))} />
          {v.lost.length > 0 && <p className="fail">This is missing in the text: {v.lost.join(", ")}</p>}
          <div className="actions"><button type="button" className="small-button" onClick={() => onUse(v.text, v.title)}>Use this</button>{current.trim() && <button type="button" className="small-button" onClick={() => onUse(`${current.trim()}\n\n${v.text}`, "")}>Add below the text</button>}</div></div>)}
        {made.length > 0 && <p className="quiet">Check every date, time and word before you send. Ask someone who knows the language well.</p>}
      </div>}</div>
  );
}

/** Comments for the students who have none yet. They appear in the table, and nothing is saved before the teacher saves. */
export function AiComments({ section, term, empty, onMade }: { section: number; term: number; empty: number[]; onMade: (rows: Data[]) => void }) {
  const ready = useAi();
  const { busy, run, note } = useAction();
  const [language, setLanguage] = useState("om"), [done, setDone] = useState(0);
  if (!ready) return null;
  const write = () => run(async () => {
    let count = 0, left = 0;
    setDone(0);
    for (let i = 0; i < empty.length; i += 15) {
      const part = empty.slice(i, i + 15);
      try {
        const r = await api("ai/comments", "POST", { section, term, language, enrollments: part });
        onMade(r.rows); count += r.rows.length; left += r.left.length;
      } catch (e) {
        if (!count) throw e;
        throw new Error(`${count} comments are in the table. Then it stopped: ${(e as Error).message}`);
      }
      setDone(Math.min(empty.length, i + 15));
    }
    return `${count} comments are in the table, not saved yet. Read each one and change what does not fit, then save.${left ? ` ${left} students got none, because their marks are not complete or the text was too long.` : ""}`;
  });
  return (
    <div className="ai-box"><div className="ai-in"><b>Suggest comments with AI</b><p className="quiet">For the {empty.length} students without a comment, from their marks, attendance, conduct and behaviour records. The AI gets no names.</p>
      <div className="filters" style={{ margin: 0 }}><Field label="Language"><Select value={language} onChange={setLanguage} options={LANGUAGES} /></Field><button type="button" disabled={busy || !empty.length} onClick={write}>{busy ? `Writing… ${done} of ${empty.length}` : "Suggest comments"}</button></div>{note}</div></div>
  );
}

/** Questions to check. Only what the teacher adds goes into the question bank. */
export function AiQuestions({ subjects, grades, onAdded, onChange }: { subjects: Data[]; grades: Data[]; onAdded: () => Promise<void>; onChange: (q: Data) => void }) {
  const ready = useAi();
  const { busy, run, note } = useAction();
  const [f, setF] = useState<Data>({ subject: "", grade_level: "", topic: "", lesson: "", count: 5, language: "en", level: "mixed" }), [made, setMade] = useState<Data[]>([]), [from, setFrom] = useState<Data>(null);
  if (!ready) return null;
  const set = (x: Data) => setF({ ...f, ...x }), drop = (i: number) => setMade(made.filter((_, j) => j !== i));
  const whole = (q: Data) => ({ subject: from.subject, grade_level: from.grade_level, text: q.text, options: q.options, correct: q.correct, marks: 1 });
  return (
    <section className="panel" style={{ marginBottom: "1.25rem" }}><h2>Make questions with AI</h2>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("ai/questions", "POST", f); setFrom(f); setMade(r.questions); return r.questions.length < r.asked ? `${r.questions.length} of ${r.asked} questions could be used.` : undefined; }); }}>
        <div className="form"><Field label="Subject"><Select required value={f.subject} empty="Choose" onChange={(v) => set({ subject: v })} options={subjects} /></Field><Field label="Grade"><Select required value={f.grade_level} empty="Choose" onChange={(v) => set({ grade_level: v })} options={grades} /></Field>
          <Field label="Topic"><input required minLength={3} maxLength={300} value={f.topic} onChange={(e) => set({ topic: e.target.value })} placeholder="For example Fractions" /></Field><Field label="How many"><input type="number" required min="1" max="10" value={f.count} onChange={(e) => set({ count: e.target.value })} /></Field>
          <Field label="Language"><Select value={f.language} onChange={(v) => set({ language: v })} options={LANGUAGES} /></Field><Field label="Difficulty"><Select value={f.level} onChange={(v) => set({ level: v })} options={[{ id: "mixed", name: "Mixed" }, { id: "easy", name: "Easy" }, { id: "medium", name: "Medium" }, { id: "hard", name: "Hard" }]} /></Field>
          <Field wide label="Text of the lesson (optional)" help="Paste the lesson, and the questions ask only about it."><textarea rows={4} maxLength={12000} value={f.lesson} onChange={(e) => set({ lesson: e.target.value })} /></Field></div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>{busy ? "Working…" : "Make questions"}</button></form>
      <div style={{ marginTop: "1rem" }}>{note}</div>
      {made.length > 0 && <p className="note warn">AI makes mistakes. Solve each question yourself before you add it.</p>}
      {made.map((q, i) => <div className="question" key={q.text}><b>{q.text}</b><div>{q.options.map((o: string, j: number) => <span key={j} className={`tag ${q.correct.includes(j) ? "good" : ""}`} style={{ margin: "0.3rem 0.3rem 0 0", whiteSpace: "normal" }}>{o}</span>)}</div><p className="quiet">{q.why}</p>
        <div className="actions"><button type="button" className="small-button" disabled={busy} onClick={() => run(async () => { await api("questions", "POST", whole(q)); drop(i); await onAdded(); return "Added to the question bank."; })}>Right, add it</button><button type="button" className="small-button" onClick={() => { onChange(whole(q)); drop(i); }}>Change first</button><button type="button" className="plain" onClick={() => drop(i)}>Throw away</button></div></div>)}
    </section>
  );
}

const WISHES = ["A warm website for a kindergarten, with short points and questions of parents", "A serious website that explains how to apply", "Write all texts again, shorter and simpler"];

/** The administrator says what the website should be like. The AI changes the draft on the screen, and nothing is saved. */
export function AiDesign({ design, onMade, undo }: { design: Data; onMade: (design: Data) => void; undo?: () => void }) {
  const state = useApi("ai"), ready = !!state.data?.ready;
  const { busy, run, note } = useAction();
  const [open, setOpen] = useState(true), [wish, setWish] = useState(""), [language, setLanguage] = useState("en");
  if (!state.data) return null;
  return (
    <div className="ai-box ai-first"><button type="button" className="ai-open" aria-expanded={open} onClick={() => setOpen(!open)}>Design it with AI</button>
      {open && !ready && <div className="ai-in"><AiMissing state={state.data} reload={state.reload} /></div>}
      {open && ready && <div className="ai-in">
        <Field label={undo ? "What should change?" : "What should the website be like?"} help="Say what makes your school special and what parents should find. The AI knows only this, your school profile and the present design."><textarea rows={5} maxLength={2000} value={wish} onChange={(e) => setWish(e.target.value)} /></Field>
        <div className="actions">{WISHES.map((w) => <button type="button" className="small-button" key={w} onClick={() => setWish(w)}>{w}</button>)}</div>
        <Field label="Language"><Select value={language} onChange={setLanguage} options={LANGUAGES} /></Field>
        <div className="actions"><button type="button" className="main-button" disabled={busy || wish.trim().length < 5} onClick={() => run(async () => { onMade((await api("ai/website", "POST", { wish, language, design })).design); return "Look at the preview. Check every text, add your pictures, then save the draft or publish."; })}>{busy ? "Designing…" : "Design"}</button>{undo && <button type="button" disabled={busy} onClick={undo}>Back to the design before</button>}</div>
        {note}</div>}</div>
  );
}
