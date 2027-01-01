"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Loading, Tag } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

const WORDS: Record<string, string> = { done: "Done", late: "Late", partly: "Partly done", missing: "Not done" };

export default function Homework() {
  const { t, has, date } = useSession();
  const list = useApi("homework");
  const family = !has("teacher", "admin", "principal", "director", "registrar", "auditor");
  return (
    <>
      <Head title={t("Homework")}>{has("teacher") && <Link className="button main-button" href="/homework/new">Give homework</Link>}</Head>
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">No homework yet.</div> : (
        <div className="scroll"><table><thead><tr><th>Homework</th><th>Section</th><th>Due</th><th>{family ? "Result" : "Checked"}</th></tr></thead>
          <tbody>{list.data.map((h: Data) => (
            <tr key={h.id}><td>{family ? <b>{h.title}</b> : <Link href={`/homework/${h.id}`}>{h.title}</Link>}<div className="quiet">{h.subject_name}, {h.teacher_name}</div>{h.text && <div>{h.text}</div>}{h.file_name && <a href={`/api/homework/${h.id}/file`}>{h.file_name}</a>}</td>
              <td>{h.section_label}</td><td className={h.due_on === today() ? "fail" : ""}>{date(h.due_on)}</td>
              <td>{family ? h.mine.map((m: Data) => <div key={m.name}>{m.name}: {m.status ? <Tag state={m.status}>{WORDS[m.status]}</Tag> : "Not checked"} {m.note}</div>) : h.checked}</td></tr>
          ))}</tbody></table></div>
      )}
    </>
  );
}
