"use client";

import { useRouter } from "next/navigation";
import { useSession } from "@/components/session";
import { Field, Head, Loading, useAction } from "@/components/ui";
import { api, query, useApi, type Data } from "@/lib/api";
import { today } from "@/lib/dates";

export default function NewHomework() {
  const { user, years } = useSession();
  const year = years.find((y) => y.status === "active");
  const classes = useApi(year ? `assignments${query({ teacher: user.id, year: year.id })}` : null);
  const { busy, run, note } = useAction();
  const router = useRouter();
  return (
    <>
      <Head title="Give homework" back={["/homework", "homework"]} />
      {note}
      {!classes.data ? <Loading error={classes.error || (year ? undefined : "No academic year is active.")} /> : (
        <form className="sheet" onSubmit={(e) => {
          e.preventDefault();
          const body = new FormData(e.currentTarget);
          if (!(body.get("file") as File)?.size) body.delete("file");
          run(async () => { await api("homework", "POST", body); router.push("/homework"); });
        }}>
          <div className="form">
            <Field label="Class"><select name="assignment" required defaultValue=""><option value="" disabled>Choose</option>{classes.data.map((a: Data) => <option key={a.id} value={a.id}>{a.section_label}: {a.subject_name}</option>)}</select></Field>
            <Field label="Title"><input name="title" required maxLength={160} /></Field>
            <Field label="Given on"><input name="given_on" type="date" required defaultValue={today()} /></Field>
            <Field label="Due on"><input name="due_on" type="date" required /></Field>
            <Field label="Instructions (optional)" wide><textarea name="text" /></Field>
            <Field label="File (optional)" help="PDF, Word, Excel, PowerPoint or picture, up to 10 MB"><input name="file" type="file" accept=".pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png" /></Field>
          </div>
          <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Give homework</button>
        </form>
      )}
    </>
  );
}
