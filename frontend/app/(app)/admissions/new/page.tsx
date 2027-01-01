"use client";

import { useRouter } from "next/navigation";
import { ApplicationForm } from "@/components/application-form";
import { Head, Loading, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";

export default function NewApplication() {
  const options = useApi("public/options");
  const { busy, run, note } = useAction();
  const router = useRouter();
  return (
    <>
      <Head title="Register applicant" back={["/admissions", "admissions"]} />
      {note}
      {!options.data ? <Loading error={options.error} /> : (
        <ApplicationForm options={options.data} busy={busy} label="Save application" submit={async (values) => {
          const ok = await run(async () => {
            const a = await api("applications", "POST", values);
            router.push(`/admissions/${a.id}`);
          });
          if (!ok) window.scrollTo(0, 0);
        }} />
      )}
    </>
  );
}
