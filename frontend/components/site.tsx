"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useApi, type Data } from "@/lib/api";
import { showTheme } from "@/lib/themes";
import { Mark } from "./school-bits";
import { SiteShell } from "./site-view";
import { Loading } from "./ui";

const Site = createContext<Data>(null);
export const useSite = () => useContext(Site);

/** The public website around every page under /site. */
export function SiteFrame({ children }: { children: ReactNode }) {
  const search = useSearchParams();
  const code = search.get("school") ?? "", preview = search.get("preview") === "1";
  const site = useApi(`public/site?${code ? `school=${encodeURIComponent(code)}&` : ""}${preview ? "preview=1" : ""}`);
  const d = site.data;
  useEffect(() => { if (d) { showTheme(d.school.theme); document.title = d.school.name; } }, [d]);
  if (!d) return <div className="public">{site.error ? <><h1>Which school?</h1><p>Choose the school from the list.</p><Link className="button main-button" href="/find">Find a school</Link></> : <Loading />}</div>;
  if (d.closed) return <div className="public"><p><Mark school={d.school} /></p><h1>{d.school.name}</h1><p>The website of this school is closed now.</p><div className="actions">{d.open && <Link className="button main-button" href={`/apply?school=${d.school.code}`}>Apply for a place</Link>}<Link className="button" href="/login">Sign in</Link><Link className="button" href="/find">Find another school</Link></div></div>;
  return (
    <Site.Provider value={d}>
      {(d.off || preview) && <p className="site-preview">{preview ? "Preview of your draft." : "The website is off."} Only you see this page{d.off ? ", because visitors see a closed notice" : ""}. <Link href="/website-design">Back to the design</Link></p>}
      <SiteShell site={d} preview={preview}>{children}</SiteShell>
    </Site.Provider>
  );
}
