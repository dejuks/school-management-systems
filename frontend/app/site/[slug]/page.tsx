"use client";

import { useParams } from "next/navigation";
import { useSite } from "@/components/site";
import { Loading } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function SitePage() {
  const { slug } = useParams();
  const { school } = useSite();
  const page = useApi(`public/page/${slug}?school=${school.code}`);
  return <div className="public site-body">{!page.data ? <Loading error={page.error && "This page does not exist."} /> : <><h1 style={{ marginBottom: "1rem" }}>{page.data.title}</h1>{page.data.text.split(/\n\s*\n/).map((p: string, i: number) => <p key={i} style={{ whiteSpace: "pre-line" }}>{p}</p>)}</>}</div>;
}
