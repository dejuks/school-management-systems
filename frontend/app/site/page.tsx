"use client";

import Link from "next/link";
import { Place } from "@/components/school-bits";
import { useSite } from "@/components/site";
import type { Data } from "@/lib/api";
import { formatDate } from "@/lib/dates";

export default function SiteHome() {
  const d = useSite();
  const banner = d.banner[0];
  const date = (iso: string) => formatDate(iso, d.school.calendar);
  return (
    <>
      <section className="site-hero" style={banner ? { backgroundImage: `linear-gradient(rgb(10 16 40 / 0.55), rgb(10 16 40 / 0.75)), url(/api/public/image/${banner.id})` } : undefined}>
        <h1>{banner?.title || d.school.name}</h1><p>{banner?.text || d.school.motto}</p>{d.open && <Link className="button" href={`/apply?school=${d.school.code}`}>Apply for a place</Link>}</section>
      <div className="public site-body">
        <div className="two-one"><section><h2>News</h2>{!d.news.length && <p>No news yet.</p>}{d.news.map((n: Data) => <article className="panel" key={n.id}><h2>{n.title}</h2>{n.image && <img src={`/api/public/image/${n.id}`} alt="" style={{ maxWidth: "100%", maxHeight: "20rem", marginBottom: "0.75rem" }} />}<p style={{ whiteSpace: "pre-line" }}>{n.text}</p><span className="quiet">{date(n.date)}</span></article>)}</section>
          <section><h2>Coming up</h2><div className="panel">{!d.events.length ? <p>No events.</p> : <ul className="todo">{d.events.map((e: Data) => <li key={e.id} style={{ padding: "0.5rem 0", borderBottom: "1px solid var(--rule)" }}><strong>{e.title}</strong><div className="quiet">{date(e.start)}</div></li>)}</ul>}</div></section></div>
        {d.school.latitude && <section className="panel"><h2>Where we are</h2><Place latitude={d.school.latitude} longitude={d.school.longitude} name={d.school.name} /></section>}
        {d.gallery.length > 0 && <section><h2>Pictures</h2><div className="site-gallery">{d.gallery.map((g: Data) => <figure key={g.id}><img src={`/api/public/image/${g.id}`} alt={g.title} loading="lazy" /><figcaption>{g.title}</figcaption></figure>)}</div></section>}
      </div>
    </>
  );
}
