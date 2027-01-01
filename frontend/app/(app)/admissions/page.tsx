"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, Tag, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

const STATES = [["", "All"], ["submitted", "Submitted"], ["under_review", "Under review"], ["assessment", "Entrance assessment"], ["offered", "Accepted"], ["waitlisted", "Waitlisted"], ["rejected", "Rejected"], ["enrolled", "Enrolled"]];

export default function Admissions() {
  const { t, has, date } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const list = useApi(`applications${query({ status: get("status"), q: get("q"), page: get("page") })}`);
  return (
    <>
      <Head title={t("Admissions")}>{has("registrar", "principal") && <Link className="button main-button" href="/admissions/new">Register applicant</Link>}</Head>
      <div className="tabs">{STATES.map(([k, v]) => <button key={k} aria-pressed={get("status") === k} onClick={() => set({ status: k, page: null })}>{v}</button>)}</div>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}>
        <Field label="Name, number or phone"><input name="q" defaultValue={get("q")} /></Field>
        <button>{t("Search")}</button>
      </form>
      {!list.data ? <Loading error={list.error} /> : !list.data.results.length ? <div className="sheet">No applications match.</div> : (
        <div className="scroll"><table>
          <thead><tr><th>Applicant</th><th>Number</th><th>Grade</th><th>Guardian phone</th><th>Received</th><th>Status</th></tr></thead>
          <tbody>{list.data.results.map((a: Data) => (
            <tr key={a.id}>
              <td><Link href={`/admissions/${a.id}`}>{a.full_name}</Link></td><td>{a.application_no}</td>
              <td>{a.grade_name}{a.stream_name && ` ${a.stream_name}`}</td><td>{a.guardian_phone}</td><td>{date(a.created_at)}</td>
              <td><Tag state={a.status}>{a.status_label}</Tag></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}
