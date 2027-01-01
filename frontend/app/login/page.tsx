"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Field, useAction } from "@/components/ui";
import { api } from "@/lib/api";
import { lastTheme, showTheme } from "@/lib/themes";
import { LANGUAGES, translate } from "@/lib/i18n";

export default function Login() {
  const { busy, run, note } = useAction();
  const [language, setLanguage] = useState("en");
  const [form, setForm] = useState({ username: "", password: "" });
  const t = (s: string) => translate(s, language);
  useEffect(() => showTheme(lastTheme()), []);
  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);
  return (
    <div className="door">
      <div className="cover">
        <div className="steps-up" aria-hidden="true">{[["KG", 24, ""], ["Grade 6", 44, "exam"], ["Grade 8", 62, "exam"], ["Grade 12", 82, "exam"], ["University", 100, ""]].map(([name, h, kind]) => <span key={name} className={kind as string} style={{ height: `${h}%` }}>{name}</span>)}</div>
        <h1>Every school, one system</h1>
        <p>From kindergarten to the Grade 12 exam, for government and private schools in the city and the countryside.</p>
      </div>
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
        <h1>{t("Sign in")}</h1>
        {note}
        <Field label={t("Username")}><input autoFocus autoComplete="username" required value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label={t("Password")}><input type="password" autoComplete="current-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <button className="main-button" disabled={busy}>{t("Sign in")}</button>
        <div className="actions">
          {LANGUAGES.map(([k, v]) => <button type="button" className="plain" key={k} aria-pressed={k === language} onClick={() => setLanguage(k)}>{v}</button>)}
        </div>
        <p>New student? <Link href="/find">Find a school and apply</Link></p>
      </form>
    </div>
  );
}
