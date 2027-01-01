"use client";

import { useSession } from "@/components/session";
import { Field, Head, Loading, Pager, useUrlState } from "@/components/ui";
import { query, useApi, words, type Data } from "@/lib/api";

const brief = (v: Data) => (v === null ? "" : JSON.stringify(v, null, 1).replace(/[{}"\n]/g, "").trim());

export default function Audit() {
  const { t } = useSession();
  const { get, set } = useUrlState({ page: "1" });
  const list = useApi(`audit${query({ q: get("q"), page: get("page") })}`);
  return (
    <>
      <Head title={t("Activity log")} note="Every change is kept here. Nobody can edit or delete these lines." />
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")), page: null }); }}><Field label="Person or record"><input name="q" defaultValue={get("q")} /></Field><button>{t("Search")}</button></form>
      {!list.data ? <Loading error={list.error} /> : <div className="scroll"><table><thead><tr><th>Time</th><th>Person</th><th>Action</th><th>Record</th><th>Details</th></tr></thead>
        <tbody>{list.data.results.map((a: Data) => <tr key={a.id}><td style={{ whiteSpace: "nowrap" }}>{new Date(a.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</td><td>{a.actor_name}</td><td>{words(a.action)}</td><td>{a.summary}</td>
          <td>{a.reason && <div>Reason: {a.reason}</div>}{(a.before || a.after) && <details><summary>Before and after</summary>{a.before && <div><b>Before</b> {brief(a.before)}</div>}{a.after && <div><b>After</b> {brief(a.after)}</div>}</details>}</td></tr>)}</tbody></table></div>}
      {list.data && <Pager page={Number(get("page"))} count={list.data.count} onPage={(page) => set({ page })} />}
    </>
  );
}
