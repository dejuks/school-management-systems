"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Head, Loading, Tag, useUrlState } from "@/components/ui";
import { num, query, useApi, type Data } from "@/lib/api";

const mark = (status: string, score: Data) => (status === "scored" ? num(score) : status || "not entered");

export default function Corrections() {
  const { t, date } = useSession();
  const { get, set } = useUrlState();
  const list = useApi(`corrections${query({ status: get("status") })}`);
  return (
    <>
      <Head title={t("Mark corrections")} note="Published marks change only here, with a reason and a second person's approval. To ask for one, open the published mark sheet and choose the mark." />
      <div className="tabs">{[["", "All"], ["pending", "Waiting"], ["approved", "Approved"], ["rejected", "Rejected"]].map(([k, v]) => <button key={k} aria-pressed={get("status") === k} onClick={() => set({ status: k })}>{v}</button>)}</div>
      {!list.data ? <Loading error={list.error} /> : !list.data.length ? <div className="sheet">No requests here.</div> : (
        <div className="scroll"><table><thead><tr><th>Student</th><th>Subject</th><th>Assessment</th><th className="num">From</th><th className="num">To</th><th>Requested by</th><th>Status</th></tr></thead>
          <tbody>{list.data.map((c: Data) => <tr key={c.id}><td><Link href={`/corrections/${c.id}`}>{c.student_name}</Link></td><td>{c.sheet_label}</td><td>{c.assessment_name}</td><td className="num">{mark(c.old_status, c.old_score)}</td><td className="num"><b>{mark(c.new_status, c.new_score)}</b></td><td>{c.requested_name}<div className="quiet">{date(c.requested_at)}</div></td><td><Tag state={c.status}>{c.status_label}</Tag></td></tr>)}</tbody></table></div>
      )}
    </>
  );
}
