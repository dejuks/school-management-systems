"use client";

import Link from "next/link";
import { type ReactNode } from "react";
import type { Data } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { Mark, Place } from "./school-bits";

/** The public website, drawn from the school's design. The editor shows the same component, so a preview is exact. */

const picture = (id: Data) => `/api/public/image/${id}`;
const Lines = ({ text }: { text: string }) => <>{text.split(/\n\s*\n/).filter(Boolean).map((p, i) => <p key={i} style={{ whiteSpace: "pre-line" }}>{p}</p>)}</>;
const LABELS: Record<string, string> = { students: "Students", teachers: "Teachers", sections: "Classes", founded: "Since" };
const NETWORKS: Record<string, string> = { facebook: "Facebook", telegram: "Telegram", youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram" };

export function SiteShell({ site, children, still, preview }: { site: Data; children: ReactNode; still?: boolean; preview?: boolean }) {
  const { school, design: d } = site;
  const at = `?school=${encodeURIComponent(school.code)}${preview ? "&preview=1" : ""}`;
  const links = Object.entries(d.links as Record<string, string>).filter(([, v]) => v);
  const stop = still ? (e: { preventDefault: () => void }) => e.preventDefault() : undefined;
  return (
    <div className={`site look-${d.look}`} data-theme={d.theme || school.theme} onClickCapture={stop}>
      {d.notice && <p className="site-notice">{d.notice}</p>}
      <header className={`site-top ${d.header}`}><Link href={`/site${at}`} className="site-id"><Mark school={school} /><span>{school.name}</span></Link>
        <nav aria-label="Website">{site.menu.map((m: Data) => <Link key={m.slug} href={`/site/${m.slug}${at}`}>{m.title}</Link>)}{site.open && <Link href={`/apply?school=${school.code}`}>Admission</Link>}<Link className="site-in" href="/login">Sign in</Link></nav></header>
      {children}
      <footer className="site-end"><div><b>{school.name}</b>{school.motto && <p>{school.motto}</p>}</div><div>{[school.address, school.phone, school.email].filter(Boolean).map((x) => <p key={x}>{x}</p>)}</div>
        {links.length > 0 && <div>{links.map(([k, v]) => <p key={k}><a href={v} target="_blank" rel="noopener noreferrer nofollow">{NETWORKS[k]}</a></p>)}</div>}</footer>
    </div>
  );
}

export function SiteHomePage({ site }: { site: Data }) {
  const { school, design: d } = site;
  const hero = d.hero, image = hero.image ?? site.banner;
  const button = site.open && hero.button && <Link className="site-button" href={`/apply?school=${school.code}`}>{hero.button}</Link>;
  const head = <div><h1>{hero.title}</h1>{hero.text && <p>{hero.text}</p>}{button}</div>;
  return (
    <main>
      {hero.style === "split" ? <section className="hero split-hero">{head}{image ? <img src={picture(image)} alt="" /> : <span className="hero-shape" aria-hidden="true" />}</section>
        : <section className={`hero ${hero.style === "photo" && image ? "photo-hero" : "plain-hero"}`} style={hero.style === "photo" && image ? { backgroundImage: `linear-gradient(rgb(8 14 32 / 0.5), rgb(8 14 32 / 0.72)), url(${picture(image)})` } : undefined}>{head}</section>}
      {d.blocks.filter((b: Data) => b.on).map((b: Data) => <Block key={b.id} b={b} site={site} />)}
    </main>
  );
}

function Block({ b, site }: { b: Data; site: Data }) {
  const { school } = site;
  const date = (iso: string) => formatDate(iso, school.calendar);
  const wrap = (children: ReactNode, kind = b.type) => <section className={`block tone-${b.tone} b-${kind}`}><div className="block-in">{b.title && <h2>{b.title}</h2>}{children}</div></section>;
  if (b.type === "text" || b.type === "principal") {
    if (!b.text && !b.image) return null;
    const words = <div><Lines text={b.text} />{b.name && <p className="signed">{b.name}</p>}</div>;
    return wrap(b.image ? <div className={`beside ${b.side ?? "left"} ${b.type === "principal" ? "person" : ""}`}>{words}<img src={picture(b.image)} alt={b.name ?? ""} loading="lazy" /></div> : words);
  }
  if (b.type === "cards") return b.items.length ? wrap(<div className="site-cards">{b.items.map((i: Data, n: number) => <div key={n}><h3>{i.title}</h3><p>{i.text}</p></div>)}</div>) : null;
  if (b.type === "faq") return b.items.length ? wrap(<div className="asks">{b.items.map((i: Data, n: number) => <details key={n}><summary>{i.title}</summary><Lines text={i.text} /></details>)}</div>) : null;
  if (b.type === "people") { const who = b.people.filter((p: Data) => p.name); return who.length ? wrap(<div className="team">{who.map((p: Data, n: number) => <div key={n}>{p.image ? <img src={picture(p.image)} alt="" loading="lazy" /> : <span className="no-face" aria-hidden="true">{p.name.split(" ").map((w: string) => w[0]).slice(0, 2).join("")}</span>}<h3>{p.name}</h3><p>{p.role}</p></div>)}</div>) : null; }
  if (b.type === "buttons") { const go = b.buttons.filter((x: Data) => x.title && /^(https?:\/\/|\/(?!\/))/.test(x.url)); return go.length ? wrap(<div className="site-go">{go.map((x: Data, n: number) => <a key={n} className="site-button" href={x.url} {...(x.url[0] === "/" ? {} : { target: "_blank", rel: "noopener noreferrer nofollow" })}>{x.title}</a>)}</div>) : null; }
  if (b.type === "numbers") {
    const rows = b.show.filter((k: string) => site.numbers[k]);
    return rows.length ? wrap(<dl className="counts">{rows.map((k: string) => <div key={k}><dd>{k === "founded" ? site.numbers[k] : Number(site.numbers[k]).toLocaleString("en-GB")}</dd><dt>{LABELS[k]}</dt></div>)}</dl>) : null;
  }
  if (b.type === "levels") return wrap(<>{b.text && <Lines text={b.text} />}<ul className="levels">{site.levels.map((l: string) => <li key={l}>{l}</li>)}</ul></>);
  if (b.type === "news") return site.news.length ? wrap(<div className="stories">{site.news.slice(0, b.count).map((n: Data) => <article key={n.id}>{n.image && <img src={picture(n.id)} alt="" loading="lazy" />}<div><time>{date(n.date)}</time><h3>{n.title}</h3>{n.text && <p style={{ whiteSpace: "pre-line" }}>{n.text}</p>}</div></article>)}</div>) : null;
  if (b.type === "events") return site.events.length ? wrap(<ul className="dates">{site.events.map((e: Data) => <li key={e.id}><time>{date(e.start)}</time><b>{e.title}</b></li>)}</ul>) : null;
  if (b.type === "gallery") return site.gallery.length ? wrap(<div className="shots">{site.gallery.slice(0, b.count).map((g: Data) => <figure key={g.id}><img src={picture(g.id)} alt={g.title} loading="lazy" /><figcaption>{g.title}</figcaption></figure>)}</div>) : null;
  if (b.type === "admission") return site.open ? wrap(<div><Lines text={b.text || "Registration is open. Send the application online, and the school will call you."} /><Link className="site-button" href={`/apply?school=${school.code}`}>Apply for a place</Link></div>) : null;
  if (b.type === "contact") return wrap(<div className="reach"><div>{b.text && <Lines text={b.text} />}<dl>{[["Address", school.address], ["Phone", school.phone], ["Email", school.email]].filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>{b.map && school.latitude && <div><Place latitude={school.latitude} longitude={school.longitude} name={school.name} /></div>}</div>);
  return null;
}
