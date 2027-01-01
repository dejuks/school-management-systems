"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head } from "@/components/ui";

export default function AllModules() {
  const { groups, t } = useSession();
  return (
    <>
      <Head title="All modules" />
      <div className="columns" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(15rem, 1fr))" }}>{groups.map((g) => (
        <section className="panel" key={g.label}><h2>{t(g.label)}</h2><ul className="todo">{g.items.map(([href, label]) => <li key={href}><Link href={href} style={{ padding: "0.4rem 0" }}>{t(label)}</Link></li>)}</ul></section>
      ))}</div>
    </>
  );
}
