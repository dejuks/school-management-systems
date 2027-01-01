"use client";

import Link from "next/link";
import { SchoolTable } from "@/components/overview";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, useUrlState } from "@/components/ui";
import { query, useApi, type Data } from "@/lib/api";

const STAGES = [{ id: "kg", name: "Kindergarten" }, { id: "primary", name: "Grades 1 to 6" }, { id: "middle", name: "Grades 7 and 8" }, { id: "secondary", name: "Grades 9 to 12" }];

export default function Schools() {
  const { has } = useSession();
  const { get, set } = useUrlState();
  const options = useApi("network/options"), areas = useApi("areas");
  const list = useApi(`schools${query({ q: get("q"), ownership: get("ownership"), stage: get("stage"), area: get("area") })}`);
  return (
    <>
      <Head title="Schools" note={list.data && `${list.data.length} in the list`}>{has("platform") && <Link className="button main-button" href="/schools/new">Add school</Link>}</Head>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q")) }); }}>
        <Field label="Name or code"><input name="q" type="search" key={get("q")} defaultValue={get("q")} /></Field>
        <Field label="Place"><Select value={get("area")} empty="All" onChange={(v) => set({ area: v })} options={(areas.data ?? []).map((a: Data) => ({ id: a.id, name: a.full_name }))} /></Field>
        <Field label="Owner"><Select value={get("ownership")} empty="All" onChange={(v) => set({ ownership: v })} options={options.data?.ownership ?? []} /></Field>
        <Field label="Teaches"><Select value={get("stage")} empty="All" onChange={(v) => set({ stage: v })} options={STAGES} /></Field>
        <button>Search</button>
      </form>
      {!list.data ? <Loading error={list.error} /> : <SchoolTable schools={list.data} />}
    </>
  );
}
