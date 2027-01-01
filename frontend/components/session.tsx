"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type Data } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { LANGUAGES, translate } from "@/lib/i18n";
import { Icon } from "./icons";
import { Mark } from "./school-bits";
import { showTheme } from "@/lib/themes";
import { FIRST_TAB, NAV, NAV_ABOVE, OFFICE, STAFF, type Group, type Item } from "./nav";

type Session = {
  user: Data;
  school: Data;
  years: Data[];
  groups: Group[];
  has: (...roles: string[]) => boolean;
  t: (text: string) => string;
  date: (iso?: string | null) => string;
  refresh: () => Promise<void>;
};

const Context = createContext<Session | null>(null);
export const useSession = () => useContext(Context)!;

export function SessionFrame({ children }: { children: ReactNode }) {
  const [base, setBase] = useState<{ user: Data; school: Data; years: Data[] } | null>(null);
  const [error, setError] = useState("");
  const [folded, setFolded] = useState(false);
  const [person, setPerson] = useState(false);
  const [shown, setShown] = useState<Record<string, boolean>>({});
  const path = usePathname();
  const params = useSearchParams();
  const router = useRouter();

  const refresh = async () => {
    try {
      const user = await api("auth/me");
      const staff = user.roles.some((r: string) => STAFF.includes(r));
      // The platform and the education offices do not belong to one school.
      const above = { name: user.area ? `${user.area}` : "All schools", code: "ALL", logo: null, calendar: "both", hidden_modules: [], show_rank: false };
      const [school, years] = await Promise.all([user.school ? api("school") : above, staff ? api("years") : []]);
      showTheme(user.theme, true);
      setBase({ user, school, years });
    } catch (e) {
      if ((e as { status?: number }).status === 401) location.href = `/login?next=${encodeURIComponent(path)}`;
      else setError((e as Error).message);
    }
  };
  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    setPerson(false);
    if (window.innerWidth <= 960) setFolded(false);
    if (base) api("auth/me").then((user) => setBase((b) => b && { ...b, user })).catch(() => {});
  }, [path]);
  useEffect(() => {
    if (base) document.documentElement.lang = base.user.language;
    if (base?.user.must_change_password && path !== "/account") router.replace("/account");
  }, [base, path, router]);

  if (error) return <main><div className="note bad" role="alert">{error}</div></main>;
  if (!base) return <main className="quiet">Loading…</main>;
  const { user, school, years } = base;
  const has = (...roles: string[]) => roles.some((r) => user.roles.includes(r));
  const t = (text: string) => translate(text, user.language);
  const active = years.find((y) => y.status === "active");
  const above = has("platform", "officer");
  const groups = (above ? NAV_ABOVE : NAV).filter((g) => !school.hidden_modules.includes(g.label)).map((g) => ({ ...g, items: g.items.filter(([, , roles]) => !roles.length || has(...roles)) })).filter((g) => g.items.length);
  const here = (href: string) => {
    const [page, search] = href.split("?");
    if (path !== page) return page !== "/" && !search && path.startsWith(page + "/") && !groups.some((g) => g.items.some(([h]) => h === path));
    if (!search) return true;
    const [key, value] = search.split("=");
    return (params.get(key) ?? (key === "tab" ? FIRST_TAB[page] : "staff")) === value;
  };
  const unread = (href: string) => (href === "/notifications" ? user.unread : href === "/chat" ? user.chat : 0);
  const link = ([href, label]: Item, icon?: string) => (
    <Link key={href} href={href} aria-current={here(href) ? "page" : undefined}>
      <span className="with-icon">{icon && <Icon name={icon} />}{t(label)}</span>
      {unread(href) > 0 && <span className="count">{unread(href)}</span>}
    </Link>
  );
  const finds = above ? "/schools" : has(...OFFICE, "teacher") ? "/students" : has("accountant") ? "/fees" : "";
  const initials = user.name.split(" ").slice(0, 2).map((w: string) => w[0]).join("").toUpperCase();

  return (
    <Context.Provider value={{ user, school, years, groups, has, t, refresh, date: (iso) => formatDate(iso, school.calendar, user.language) }}>
      <header className="topbar">
        <button className="icon-link" aria-label="Show or hide the menu" aria-expanded={!folded} onClick={() => setFolded(!folded)}><Icon name="menu" size={22} /></button>
        <Link className="brand" href="/"><Mark school={school} /><span>{school.name}</span></Link>
        {finds && <form role="search" onSubmit={(e) => { e.preventDefault(); const q = String(new FormData(e.currentTarget).get("q")).trim(); if (q) router.push(above ? `/schools?q=${encodeURIComponent(q)}` : finds === "/fees" ? `/fees?tab=invoices&q=${encodeURIComponent(q)}` : `/students?q=${encodeURIComponent(q)}`); }}>
          <input name="q" type="search" aria-label={above ? "Find a school" : "Find a student"} placeholder={above ? "Find a school by name or code" : "Find a student by name or number"} />
        </form>}
        <span style={finds ? undefined : { marginLeft: "auto" }} className="hide-small">
          <select aria-label="Language" value={user.language} onChange={async (e) => { await api("auth/me", "PATCH", { language: e.target.value }); refresh(); }}>{LANGUAGES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        </span>
        {!above && <><Link className="icon-link hide-small" href="/calendar" aria-label={t("Calendar")} title={t("Calendar")}><Icon name="calendar" size={20} /></Link>
        <Link className="icon-link hide-small" href="/tasks" aria-label="To do" title="To do"><Icon name="task" size={20} /></Link></>}
        {has(...STAFF, "parent") && <Link className="icon-link" href="/chat" aria-label={`Chat, ${user.chat} unread`} title="Chat"><Icon name="chat" size={20} />{user.chat > 0 && <span className="count">{user.chat}</span>}</Link>}
        {!above && <Link className="icon-link" href="/notifications" aria-label={`Notifications, ${user.unread} unread`} title={t("Notifications")}><Icon name="bell" size={20} />{user.unread > 0 && <span className="count">{user.unread}</span>}</Link>}
        <div className="person">
          <button aria-expanded={person} aria-label={`Account of ${user.name}`} onClick={() => setPerson(!person)}><span className="face">{initials}</span></button>
          {person && <div className="drop">
            <div><b>{user.name}</b><div className="quiet">{user.username}</div></div>
            <Link href="/account">Password and colours</Link>
            {has(...STAFF) && <Link href="/payslips">My payslips</Link>}
            {!above && (school.website || has("admin", "principal")) && <Link href={`/site?school=${school.code}`}>School website</Link>}
            <select aria-label="Language" value={user.language} onChange={async (e) => { await api("auth/me", "PATCH", { language: e.target.value }); refresh(); }}>{LANGUAGES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            <button onClick={async () => { await api("auth/logout", "POST"); location.href = "/login"; }}>{t("Sign out")}</button>
          </div>}
        </div>
      </header>
      <div className={folded ? "frame wide" : "frame"}>
        <aside className="side">
          <div className="year"><span>{above ? (has("platform") ? "Platform" : "Education office") : active ? active.name : school.name}</span><Link className="icon-link" href="/modules" aria-label="All modules" title="All modules"><Icon name="grid" /></Link></div>
          <nav aria-label="Main">
            {groups.map((g) => {
              if (g.items.length === 1) return link(g.items[0], g.icon);
              const inside = g.items.some(([href]) => here(href));
              const open = shown[g.label] ?? inside;
              return (
                <div key={g.label} className="group">
                  <button type="button" aria-expanded={open} onClick={() => setShown({ ...shown, [g.label]: !open })}>
                    <span className="with-icon"><Icon name={g.icon} />{t(g.label)}</span><Icon name={open ? "down" : "right"} size={16} />
                  </button>
                  {open && <div className="sub">{g.items.map((i) => link(i))}</div>}
                </div>
              );
            })}
          </nav>
        </aside>
        <main>{children}</main>
      </div>
    </Context.Provider>
  );
}
