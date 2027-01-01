"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ApplicationForm } from "@/components/application-form";
import { Loading, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { showTheme } from "@/lib/themes";

export default function ApplyPage() {
  return <Suspense><Apply /></Suspense>;
}

function Apply() {
  const code = useSearchParams().get("school") ?? "";
  const at = code ? `?school=${encodeURIComponent(code)}` : "";
  const options = useApi(`public/options${at}`);
  const { busy, run, note } = useAction();
  const [number, setNumber] = useState("");
  useEffect(() => { if (options.data) showTheme(options.data.school.theme); }, [options.data]);
  if (!options.data) return <div className="public">{options.error ? <><h1>Which school?</h1><p>Choose the school you want to apply to.</p><Link className="button main-button" href="/find">Find a school</Link></> : <Loading />}</div>;
  const { school, open } = options.data;
  return (
    <div className="public">
      <Link className="back" href="/login">Back to sign in</Link>
      <h1 style={{ marginBottom: "1rem" }}>Apply to {school.name}</h1>
      {number ? (
        <div className="note good" role="status">
          <p><b>Your application number is {number}.</b> Write it down.</p>
          <p>The school will call the guardian&apos;s phone. Bring the birth certificate and the last report card when you visit{school.phone ? `, or call ${school.phone} with questions` : ""}.</p>
        </div>
      ) : !open ? <div className="note">The school is not accepting online applications now. Please visit the registrar&apos;s office.</div> : (
        <>
          <p>The school uses this information only to decide on admission and to contact the family.</p>
          <ApplicationForm options={options.data} busy={busy} label="Send application" submit={(values) => run(async () => {
            const result = await api(`public/apply${at}`, "POST", values);
            setNumber(result.application_no);
            window.scrollTo(0, 0);
          })} />
          <div style={{ marginTop: "1rem" }}>{note}</div>
        </>
      )}
    </div>
  );
}
