"use client";

import { api, type Data } from "@/lib/api";
import { useSession } from "./session";
import { Field, Tag, useAction } from "./ui";

const TYPES = [["birth_certificate", "Birth certificate"], ["report_card", "Previous report card"], ["transfer_letter", "Transfer or clearance letter"], ["photo", "Photo"], ["guardian_id", "Guardian ID"], ["medical", "Medical document"], ["other", "Other"]];

export function Documents({ owner, id, rows, reload, canEdit }: { owner: "student" | "application"; id: number; rows: Data[]; reload: () => Promise<void>; canEdit: boolean }) {
  const { busy, run, note } = useAction();
  const { date } = useSession();
  return (
    <section className="sheet">
      <h2>Documents</h2>
      {note}
      {rows?.length ? (
        <table><tbody>{rows.map((d) => (
          <tr key={d.id}>
            <td><a href={`/api/documents/${d.id}/file`}>{d.type_label}</a><div className="quiet">{d.name}, {date(d.uploaded_at)}</div></td>
            <td className="right">{d.verified ? <Tag state="approved">Checked</Tag> : canEdit ? <button disabled={busy} onClick={() => run(async () => { await api(`documents/${d.id}/verify`, "POST", { verified: true }); await reload(); })}>Mark as checked</button> : <Tag state="pending">Not checked</Tag>}</td>
          </tr>
        ))}</tbody></table>
      ) : <p>No documents yet.</p>}
      {canEdit && (
        <form className="filters" style={{ margin: "1rem 0 0" }} onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget, body = new FormData(form);
          body.set(owner, String(id));
          run(async () => { await api("documents", "POST", body); form.reset(); await reload(); return "Document added."; });
        }}>
          <Field label="Type"><select name="type" required>{TYPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="File" help="PDF, JPG or PNG, up to 5 MB"><input name="file" type="file" accept=".pdf,.jpg,.jpeg,.png" required /></Field>
          <button disabled={busy}>Add document</button>
        </form>
      )}
    </section>
  );
}
