"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AiDesign } from "@/components/ai";
import { useSession } from "@/components/session";
import { ThemePicker } from "@/components/school-bits";
import { SiteHomePage, SiteShell } from "@/components/site-view";
import { Field, Head, Loading, Select, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const KINDS: Record<string, [name: string, about: string, blank: Data]> = {
  text: ["Text and picture", "Your own words", { title: "About our school", text: "", image: null, side: "right" }],
  principal: ["Message of the principal", "A letter with photo and name", { title: "Message of the principal", name: "", text: "", image: null }],
  cards: ["Short points", "For example what makes the school special", { title: "Why our school", items: [{ title: "", text: "" }] }],
  numbers: ["School in numbers", "Counted by the system", { title: "Our school in numbers", show: ["students", "teachers"] }],
  people: ["Staff and teachers", "People you choose, with or without a photo. Ask them first", { title: "Our team", people: [{ name: "", role: "", image: null }] }],
  buttons: ["Buttons to other pages", "For example a form, a video or your own page", { title: "Useful links", buttons: [{ title: "", url: "" }] }],
  levels: ["Grades", "The grades the school teaches", { title: "What we teach", text: "" }],
  news: ["News", "From News and pictures", { title: "News", count: 6 }],
  events: ["Coming up", "From the calendar, only dates for everybody", { title: "Coming up" }],
  gallery: ["Gallery", "From News and pictures", { title: "Pictures", count: 12 }],
  admission: ["Admission", "With the button to apply. Hidden while applications are closed", { title: "Join our school", text: "" }],
  faq: ["Questions and answers", "", { title: "Questions of parents", items: [{ title: "", text: "" }] }],
  contact: ["Contact and map", "From the school profile", { title: "Where we are", text: "", map: true }],
};
const LOOKS = [["modern", "Modern", "Large and calm"], ["formal", "Formal", "Classic letters"], ["friendly", "Friendly", "Round, for children"]];
const HEADERS = [{ id: "light", name: "White" }, { id: "dark", name: "Colour of the school" }, { id: "centre", name: "Logo in the middle" }];
const HEROES = [{ id: "photo", name: "Text on a large picture" }, { id: "split", name: "Text beside a picture" }, { id: "plain", name: "Colour without picture" }];
const TONES = [{ id: "plain", name: "White" }, { id: "tint", name: "Light colour" }, { id: "dark", name: "Dark colour" }];
const NUMBERS = [["students", "Students"], ["teachers", "Teachers"], ["sections", "Classes"], ["founded", "Year the school opened"]];
const NETS = [["facebook", "Facebook"], ["telegram", "Telegram"], ["youtube", "YouTube"], ["tiktok", "TikTok"], ["instagram", "Instagram"]];

export default function WebsiteDesign() {
  const { has, school, date, refresh } = useSession();
  const allowed = has("admin", "principal");
  const saved = useApi(allowed ? "website" : null), site = useApi(allowed ? `public/site?school=${school.code}&preview=1` : null);
  const [before, setBefore] = useState<Data>(null);
  const [d, setD] = useState<Data>(null), [open, setOpen] = useState("style"), [add, setAdd] = useState("text");
  const { busy, run, note } = useAction();
  useEffect(() => { if (saved.data && !d) setD(saved.data.draft); }, [saved.data, d]);
  const s = saved.data;
  const dirty = !!d && !!s && JSON.stringify(d) !== JSON.stringify(s.draft);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  if (!allowed) return <div className="note warn">The administrator and the principal design the website.</div>;
  if (!s || !d || !site.data) return <Loading error={saved.error || site.error} />;
  const set = (x: Data) => setD({ ...d, ...x }), hero = (x: Data) => set({ hero: { ...d.hero, ...x } });
  const block = (id: string, x: Data) => set({ blocks: d.blocks.map((b: Data) => (b.id === id ? { ...b, ...x } : b)) });
  const move = (i: number, by: number) => { const rows = [...d.blocks]; [rows[i], rows[i + by]] = [rows[i + by], rows[i]]; set({ blocks: rows }); };
  const store = async () => { const r = await api("website", "PUT", { design: d }); setD(r.draft); await saved.reload(); };
  const insert = () => { let n = 1; while (d.blocks.some((b: Data) => b.id === `${add}-${n}`)) n++; const id = `${add}-${n}`; set({ blocks: [...d.blocks, { id, type: add, tone: "plain", on: true, ...structuredClone(KINDS[add][2]) }] }); setOpen(id); };
  const turn = (on: boolean) => confirm(on ? "Open the website for everybody?" : "Close the website? Visitors then see only the name of the school and that the website is closed. Nothing is deleted.") && run(async () => { await api("website/switch", "POST", { on }); await saved.reload(); await refresh(); return on ? "The website is on." : "The website is off."; });
  const pictures = { list: s.pictures as Data[], reload: saved.reload };
  const fold = (key: string) => setOpen(open === key ? "" : key);
  const live = s.on && s.allowed;
  return (
    <>
      <Head title="School website" note={<>Your address: <a href={`/w/${school.code}`} target="_blank">{typeof location === "undefined" ? "" : location.origin}/w/{school.code}</a></>}>
        <button disabled={busy || !dirty} onClick={() => run(async () => { await store(); return "Draft saved. Visitors do not see it yet."; })}>Save draft</button>
        <button className="main-button" disabled={busy || (!dirty && !s.changed && !!s.published_at)} onClick={() => run(async () => { await store(); await api("website/publish", "POST", {}); await saved.reload(); return live ? "Published. Visitors see the new design." : "Published. Switch the website on, so that visitors can see it."; })}>Publish</button></Head>
      {note}
      <section className="panel switch-row"><p><Tag state={live ? "active" : "cancelled"}>{live ? "Website is on" : "Website is off"}</Tag> {!s.allowed ? "The platform administrator closed this website. Ask them to allow it again." : live ? "Everybody can see it." : "Only the administrator and the principal can see it."}
        <span className="quiet"> {dirty ? "You have changes that are not saved." : s.changed ? "The draft is not published yet." : s.published_at ? `Published ${date(s.published_at.slice(0, 10))}.` : "You have not published your own design yet, so the starting design is shown."}</span></p>
        <button className={s.on ? "danger" : "main-button"} disabled={busy || (!s.allowed && !s.on)} onClick={() => turn(!s.on)}>{s.on ? "Switch off" : "Switch on"}</button></section>
      <div className="maker">
        <div>
          <AiDesign design={d} onMade={(x) => { setBefore(d); setD(x); }} undo={before ? () => { setD(before); setBefore(null); } : undefined} />
          <Part title="Style and colours" open={open === "style"} toggle={() => fold("style")}>
            <div className="looks" role="group" aria-label="Look">{LOOKS.map(([id, name, about]) => <button type="button" key={id} aria-pressed={d.look === id} onClick={() => set({ look: id })}>{name}<small>{about}</small></button>)}</div>
            <p style={{ margin: "1rem 0 0.4rem", fontWeight: 600 }}>Colours</p><ThemePicker value={d.theme} onPick={(theme) => set({ theme })} own="Same as the school" ownTheme={site.data.school.theme} />
            <div className="form" style={{ marginTop: "1rem" }}><Field label="Top of the page"><Select value={d.header} onChange={(header) => set({ header })} options={HEADERS} /></Field>
              <Field label="Notice above everything (optional)" help="For example: Registration closes on 30 Nehase"><input maxLength={200} value={d.notice} onChange={(e) => set({ notice: e.target.value })} /></Field></div>
          </Part>
          <Part title="First screen" open={open === "hero"} toggle={() => fold("hero")}>
            <div className="form"><Field label="Layout"><Select value={d.hero.style} onChange={(style) => hero({ style })} options={HEROES} /></Field>
              <Field label="Headline"><input maxLength={120} value={d.hero.title} onChange={(e) => hero({ title: e.target.value })} /></Field><Field label="Text below"><textarea maxLength={400} value={d.hero.text} onChange={(e) => hero({ text: e.target.value })} /></Field>
              <Field label="Button to apply" help="Shown while the school accepts applications. Empty: no button."><input maxLength={40} value={d.hero.button} onChange={(e) => hero({ button: e.target.value })} /></Field>
              {d.hero.style !== "plain" && <Picture value={d.hero.image} onPick={(image) => hero({ image })} {...pictures} />}</div>
          </Part>
          <h2 style={{ margin: "1.25rem 0 0.6rem" }}>Sections</h2>
          {d.blocks.map((b: Data, i: number) => (
            <Part key={b.id} title={b.title || KINDS[b.type][0]} note={KINDS[b.type][0]} off={!b.on} open={open === b.id} toggle={() => fold(b.id)}
              tools={<><button type="button" className="small-button" aria-label={`Move ${b.title} up`} disabled={!i} onClick={() => move(i, -1)}>Up</button><button type="button" className="small-button" aria-label={`Move ${b.title} down`} disabled={i === d.blocks.length - 1} onClick={() => move(i, 1)}>Down</button><label className="check"><input type="checkbox" checked={b.on} aria-label={`Show ${b.title}`} onChange={(e) => block(b.id, { on: e.target.checked })} />Show</label></>}>
              <p className="quiet">{KINDS[b.type][1]}</p>
              <div className="form"><Field label="Title"><input maxLength={120} value={b.title} onChange={(e) => block(b.id, { title: e.target.value })} /></Field><Field label="Background"><Select value={b.tone} onChange={(tone) => block(b.id, { tone })} options={TONES} /></Field>
                {"name" in b && <Field label="Name and position"><input maxLength={120} value={b.name} onChange={(e) => block(b.id, { name: e.target.value })} /></Field>}
                {"text" in b && <Field label={b.type === "contact" ? "Office hours or directions (optional)" : ["levels", "admission"].includes(b.type) ? "Text (optional)" : "Text"} help="An empty line starts a new paragraph."><textarea rows={5} maxLength={5000} value={b.text} onChange={(e) => block(b.id, { text: e.target.value })} /></Field>}
                {"count" in b && <Field label="How many"><input type="number" min="1" max="24" value={b.count} onChange={(e) => block(b.id, { count: Number(e.target.value) })} /></Field>}
                {"image" in b && <Picture value={b.image} onPick={(image) => block(b.id, { image })} {...pictures} />}
                {"side" in b && b.image && <Field label="Picture is on the"><Select value={b.side} onChange={(side) => block(b.id, { side })} options={[{ id: "right", name: "Right" }, { id: "left", name: "Left" }]} /></Field>}
                {"show" in b && <div className="field"><span>Everybody will see</span>{NUMBERS.map(([k, v]) => <label className="check" key={k}><input type="checkbox" checked={b.show.includes(k)} onChange={(e) => block(b.id, { show: e.target.checked ? [...b.show, k] : b.show.filter((x: string) => x !== k) })} />{v}</label>)}</div>}
                {"map" in b && <label className="check"><input type="checkbox" checked={b.map} onChange={(e) => block(b.id, { map: e.target.checked })} />Show the map</label>}</div>
              {"items" in b && <div style={{ marginTop: "1rem" }}>{b.items.map((it: Data, n: number) => { const change = (x: Data) => block(b.id, { items: b.items.map((y: Data, m: number) => (m === n ? { ...y, ...x } : y)) }); return <div className="part-item" key={n}><Field label={b.type === "faq" ? "Question" : "Point"}><input maxLength={160} value={it.title} onChange={(e) => change({ title: e.target.value })} /></Field><Field label={b.type === "faq" ? "Answer" : "Text"}><textarea rows={2} maxLength={1000} value={it.text} onChange={(e) => change({ text: e.target.value })} /></Field><div><button type="button" className="plain" onClick={() => block(b.id, { items: b.items.filter((_: Data, m: number) => m !== n) })}>Remove</button></div></div>; })}
                {b.items.length < 12 && <button type="button" className="small-button" onClick={() => block(b.id, { items: [...b.items, { title: "", text: "" }] })}>Add {b.type === "faq" ? "question" : "point"}</button>}</div>}
              {"people" in b && <div style={{ marginTop: "1rem" }}>{b.people.map((it: Data, n: number) => { const change = (x: Data) => block(b.id, { people: b.people.map((y: Data, m: number) => (m === n ? { ...y, ...x } : y)) }); return <div className="part-item" key={n}><Field label="Name"><input maxLength={120} value={it.name} onChange={(e) => change({ name: e.target.value })} /></Field><Field label="Work in the school"><input maxLength={120} value={it.role} onChange={(e) => change({ role: e.target.value })} /></Field><Picture value={it.image} onPick={(image) => change({ image })} {...pictures} /><div><button type="button" className="plain" onClick={() => block(b.id, { people: b.people.filter((_: Data, m: number) => m !== n) })}>Remove</button></div></div>; })}
                {b.people.length < 24 && <button type="button" className="small-button" onClick={() => block(b.id, { people: [...b.people, { name: "", role: "", image: null }] })}>Add person</button>}</div>}
              {"buttons" in b && <div style={{ marginTop: "1rem" }}>{b.buttons.map((it: Data, n: number) => { const change = (x: Data) => block(b.id, { buttons: b.buttons.map((y: Data, m: number) => (m === n ? { ...y, ...x } : y)) }); return <div className="part-item" key={n}><Field label="Words on the button"><input maxLength={60} value={it.title} onChange={(e) => change({ title: e.target.value })} /></Field><Field label="Web address"><input inputMode="url" maxLength={300} placeholder="https://" value={it.url} onChange={(e) => change({ url: e.target.value })} /></Field><div><button type="button" className="plain" onClick={() => block(b.id, { buttons: b.buttons.filter((_: Data, m: number) => m !== n) })}>Remove</button></div></div>; })}
                {b.buttons.length < 8 && <button type="button" className="small-button" onClick={() => block(b.id, { buttons: [...b.buttons, { title: "", url: "" }] })}>Add button</button>}</div>}
              <p style={{ margin: "1rem 0 0" }}><button type="button" className="small-button danger" onClick={() => confirm("Remove this section from the draft?") && set({ blocks: d.blocks.filter((x: Data) => x.id !== b.id) })}>Remove section</button></p>
            </Part>
          ))}
          <div className="actions" style={{ alignItems: "end", margin: "0.75rem 0 1.25rem" }}><Field label="Another section"><Select value={add} onChange={setAdd} options={Object.entries(KINDS).map(([id, [name]]) => ({ id, name }))} /></Field><button type="button" disabled={d.blocks.length >= 30} onClick={insert}>Add</button></div>
          <Part title="Facebook, Telegram and others" open={open === "links"} toggle={() => fold("links")}><div className="form">{NETS.map(([k, v]) => <Field key={k} label={v}><input type="text" inputMode="url" placeholder="https://" value={d.links[k] ?? ""} onChange={(e) => set({ links: { ...d.links, [k]: e.target.value } })} /></Field>)}</div></Part>
          <p className="quiet">More pages for the menu are in <Link href="/website?tab=pages">Pages</Link>. News and gallery pictures are in <Link href="/website?tab=posts">News and pictures</Link>. Name, logo, phone and map come from <Link href="/setup?tab=school">School profile</Link>.</p>
          <button type="button" className="plain" onClick={() => confirm("Put the starting design in the draft? Your present draft is replaced when you save.") && setD(s.start)}>Begin again with the starting design</button>
        </div>
        <section className="screen" aria-label="Preview"><p><b>Preview</b><a href={`/site?school=${school.code}&preview=1`} target="_blank">Open the saved draft in full size</a></p><div className="screen-in"><div><SiteShell still site={{ ...site.data, design: d }}><SiteHomePage site={{ ...site.data, design: d }} /></SiteShell></div></div></section>
      </div>
    </>
  );
}

function Part({ title, note, open, toggle, tools, off, children }: { title: string; note?: string; open: boolean; toggle: () => void; tools?: React.ReactNode; off?: boolean; children: React.ReactNode }) {
  return <div className={`part ${off ? "hidden-part" : ""}`}><div className="part-row"><button type="button" aria-expanded={open} onClick={toggle}>{title}{note && note !== title && <small>{note}</small>}</button>{tools}</div>{open && <div className="part-more">{children}</div>}</div>;
}

function Picture({ value, onPick, list, reload }: { value: Data; onPick: (id: Data) => void; list: Data[]; reload: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  return (
    <div className="field"><span>Picture</span>{value && <img className="thumb" src={`/api/public/image/${value}`} alt="" />}
      <Select aria-label="Picture" value={value} empty="No picture" onChange={(v) => onPick(v ? Number(v) : null)} options={list.map((p) => ({ id: p.id, name: p.title }))} />
      <input type="file" aria-label="New picture" accept=".jpg,.jpeg,.png" disabled={busy} onChange={(e) => { const input = e.currentTarget, file = input.files?.[0]; if (!file) return; const body = new FormData(); body.set("kind", "design"); body.set("title", file.name.replace(/\.\w+$/, "").slice(0, 120) || "Picture"); body.set("date", today()); body.set("image", file); run(async () => { const p = await api("web-posts", "POST", body); await reload(); onPick(p.id); input.value = ""; }); }} />
      <small>Choose one of your pictures, or add a new JPG or PNG up to 5 MB. Ask the parents before you show children.</small>{note}</div>
  );
}
