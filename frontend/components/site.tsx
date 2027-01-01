"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useApi, type Data } from "@/lib/api";
import { showTheme } from "@/lib/themes";
import { Mark } from "./school-bits";
import { Loading } from "./ui";

const Site = createContext<Data>(null);
export const useSite = () => useContext(Site);

/** The public website around every page under /site. */
export function SiteFrame({ children }: { children: ReactNode }) {
  const code = useSearchParams().get("school") ?? "";
  const site = useApi(`public/site${code ? `?school=${encodeURIComponent(code)}` : ""}`);
  const d = site.data;
  useEffect(() => { if (d) showTheme(d.school.theme); }, [d]);
  if (!d) return <div className="public">{site.error ? <><h1>Which school?</h1><p>Choose the school from the list.</p><Link className="button main-button" href="/find">Find a school</Link></> : <Loading />}</div>;
  const at = `?school=${d.school.code}`;
  return (
    <Site.Provider value={d}>
      <header className="site-head"><Link href={`/site${at}`} className="site-name"><Mark school={d.school} />{d.school.name}</Link>
        <nav aria-label="Website">{d.menu.map((m: Data) => <Link key={m.slug} href={`/site/${m.slug}${at}`}>{m.title}</Link>)}{d.open && <Link href={`/apply${at}`}>Admission</Link>}<Link className="button" href="/login">Sign in</Link></nav></header>
      {children}
      <footer className="site-foot"><b>{d.school.name}</b><div>{[d.school.address, d.school.phone, d.school.email].filter(Boolean).join(", ")}</div></footer>
    </Site.Provider>
  );
}
