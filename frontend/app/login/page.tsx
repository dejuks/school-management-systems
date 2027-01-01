"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SchoolScene } from "@/components/school-scene";
import { Field, useAction } from "@/components/ui";
import { api } from "@/lib/api";
import { lastTheme, showTheme } from "@/lib/themes";
import { LANGUAGES, translate } from "@/lib/i18n";

export default function Login() {
  const { busy, run, note } = useAction();
  const [language, setLanguage] = useState("en");
  const [seen, setSeen] = useState(false);
  const [form, setForm] = useState({ username: "", password: "" });
  const t = (s: string) => translate(s, language);
  useEffect(() => showTheme(lastTheme()), []);
  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);
  return (
    <div className="gate">
      <SchoolScene />
      <div className="gate-words"><h1>Good morning, school.</h1><p>One place for students, teachers and parents, from Nursery to graduation.</p></div>
      <form onSubmit={(e) => {
        e.preventDefault();
        run(async () => {
          await api("auth/login", "POST", form);
          const next = new URLSearchParams(location.search).get("next") ?? "/";
          // Only follow addresses inside this site.
          const target = new URL(next, location.origin);
          location.href = target.origin === location.origin ? target.pathname + target.search : "/";
        });
      }}>
        <div className="gate-head"><svg viewBox="0 0 48 48" aria-hidden="true"><path d="M3 18 24 8l21 10-21 10z" fill="var(--side)" /><path d="M12 24v10q12 8 24 0V24l-12 6z" fill="var(--ink)" /><path d="M41 20v13" stroke="var(--accent)" strokeWidth="3" strokeLinecap="round" /><circle cx="41" cy="36" r="3.500" fill="var(--accent)" /></svg><h2>{t("Sign in")}</h2></div>
        {note}
        <Field label={t("Username")}><input autoFocus autoComplete="username" required value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label={t("Password")}><span className="secret"><input type={seen ? "text" : "password"} autoComplete="current-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /><button type="button" aria-pressed={seen} onClick={() => setSeen(!seen)}>{seen ? "Hide" : "Show"}</button></span></Field>
        <button className="main-button" disabled={busy}>{t("Sign in")}</button>
        <p className="quiet">Forgot your password? The administrator of your school gives you a new one.</p>
        <Link className="gate-apply" href="/find"><b>New student?</b> Find a school and apply</Link>
        <div className="gate-languages" role="group" aria-label="Language">{LANGUAGES.map(([k, v]) => <button type="button" key={k} aria-pressed={k === language} onClick={() => setLanguage(k)}>{v}</button>)}</div>
      </form>
    </div>
  );
}
