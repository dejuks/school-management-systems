"use client";

import { useParams } from "next/navigation";
import { AiWriter } from "@/components/ai";
import { MODULES } from "@/components/modules";
import { useSession } from "@/components/session";
import { Head, Loading, Records, Tabs, useUrlState, type FieldSpec } from "@/components/ui";
import { useOptions } from "@/lib/api";

/** One page for every plain list-and-form module. What each one shows is described in components/modules.tsx. */
export default function ModulePage() {
  const { module } = useParams<{ module: string }>();
  const session = useSession();
  const { get, set } = useUrlState();
  const config = MODULES[module];
  const tabs = (config?.tabs ?? []).filter((t) => !t.roles || session.has(...t.roles));
  const tab = tabs.find((t) => t.key === get("tab")) ?? tabs[0];
  const sources = [...new Set((tab?.list && session.has(...tab.list.write) ? tab.list.fields : []).flatMap((f) => (f.from ? [f.from] : [])))];
  const options = useOptions(sources);
  if (!config) return <Loading error="This page does not exist. Choose a page from the menu." />;
  if (!tab) return <Loading error="Your role does not include this page." />;
  const list = tab.list;
  const fields: FieldSpec[] = (list?.fields ?? []).map((f) => (f.from ? { ...f, options: options[f.from]?.map((o) => ({ id: o.id, name: o[f.fromLabel ?? "name"] })) } : f));
  return (
    <>
      <Head title={session.t(config.title)} note={config.note} />
      {tabs.length > 1 && <Tabs items={tabs.map((t) => [t.key, t.label])} value={tab.key} onPick={(k) => set({ tab: k, edit: null })} />}
      {tab.render ? <tab.render key={tab.key} /> : list && (
        <Records key={tab.key} {...list} assist={list.path === "web-pages" ? (v, put) => <AiWriter form="web" current={v.text ?? ""} onUse={(text, title) => put({ ...v, text, ...(title && !v.title ? { title } : {}) })} /> : undefined} fields={fields} editable={session.has(...list.write)} columns={list.columns.map(([label, show, num]) => ({ label, num, show: (r) => (typeof show === "string" ? r[show] : show(r, session.date)) }))} />
      )}
    </>
  );
}
