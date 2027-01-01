"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { ThemePicker } from "@/components/school-bits";
import { Field, Head, useAction } from "@/components/ui";
import { api } from "@/lib/api";

const EMPTY = { current: "", new: "", again: "" };

export default function Account() {
  const { t, user, refresh } = useSession();
  const [form, setForm] = useState(EMPTY);
  const { busy, run, note } = useAction();
  return (
    <>
      <Head title={t("My account")} note={`Username: ${user.username}`} />
      {user.must_change_password && <div className="note warn">You signed in with a temporary password. Choose your own password to continue.</div>}
      {note}
      {!user.must_change_password && <section className="sheet"><h2>Colours</h2><p>Only you see this choice.</p><ThemePicker value={user.own_theme} own={user.school ? "Colours of the school" : undefined} onPick={(id) => run(async () => { await api("auth/me", "PATCH", { theme: id }); await refresh(); })} /></section>}
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => {
        if (form.new !== form.again) throw new Error("The two new passwords are not the same.");
        await api("auth/password", "POST", form); setForm(EMPTY); await refresh(); return "Password changed.";
      }); }}>
        <h2>Change password</h2>
        <div className="form">
          <Field label="Current password"><input type="password" autoComplete="current-password" required value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} /></Field>
          <Field label="New password" help="At least 8 characters, not a common word."><input type="password" autoComplete="new-password" minLength={8} required value={form.new} onChange={(e) => setForm({ ...form, new: e.target.value })} /></Field>
          <Field label="New password again"><input type="password" autoComplete="new-password" required value={form.again} onChange={(e) => setForm({ ...form, again: e.target.value })} /></Field>
        </div>
        <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Change password</button>
      </form>
    </>
  );
}
