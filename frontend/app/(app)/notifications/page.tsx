"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Loading, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

export default function Notifications() {
  const { t, date, refresh } = useSession();
  const list = useApi("notifications");
  const { busy, run, note } = useAction();
  return (
    <>
      <Head title={t("Notifications")}>{list.data?.results.some((n: Data) => !n.read) && <button disabled={busy} onClick={() => run(async () => { await api("notifications/read-all", "POST", {}); await list.reload(); await refresh(); })}>Mark all as read</button>}</Head>
      {note}
      {!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="sheet">You have no notifications.</div> : (
        <div className="scroll"><table><tbody>{list.data.results.map((n: Data) => <tr key={n.id}><td>{n.link ? <Link href={n.link}>{n.title}</Link> : <b>{n.title}</b>} {!n.read && <Tag state="late">New</Tag>}{n.body && <div>{n.body}</div>}</td><td className="right quiet">{date(n.at)}</td></tr>)}</tbody></table></div>
      )}
    </>
  );
}
