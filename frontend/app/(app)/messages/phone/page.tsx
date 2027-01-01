"use client";

import { useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { Field, Head, Loading, Select, Tag, useAction } from "@/components/ui";
import { api, useApi, type Data } from "@/lib/api";

const KEYS = ["way", "address", "username", "sim", "pause", "daily_limit", "from_hour", "to_hour", "both_parents"];

export default function Phone() {
  const { has } = useSession();
  const saved = useApi("sms-sender");
  const canEdit = has("admin", "principal");
  const [form, setForm] = useState<Data>(null), [to, setTo] = useState("");
  const { busy, run, note, setMessage } = useAction();
  const d = saved.data;
  useEffect(() => { if (d && !form) setForm({ ...Object.fromEntries(KEYS.map((k) => [k, d[k] ?? ""])), password: "" }); }, [d, form]);
  const reload = saved.reload;
  useEffect(() => { const timer = setInterval(() => reload(), 15000); return () => clearInterval(timer); }, [reload]);
  if (!d || !form) return <Loading error={saved.error} />;
  const set = (x: Data) => setForm({ ...form, ...x }), phone = form.way === "phone" || form.way === "cloud";
  const ways = [{ id: "off", name: "No SMS" }, ...(d.on_network || d.way === "phone" ? [{ id: "phone", name: "Our phone, on the school's Wi-Fi" }] : []), { id: "cloud", name: "Our phone, over the internet" }, ...(d.provider || d.way === "provider" ? [{ id: "provider", name: "SMS company" }] : [])];
  return (
    <>
      <Head title="Phone for SMS" back={["/messages", "email and SMS"]} note="One Android phone of the school sends the SMS to parents, from its own number and with its own airtime." />
      {!d.running && <div className="note warn">The messenger program is not running, so SMS, emails and reminders wait. Start the system with start.cmd and keep the window named ESMS messenger open.</div>}
      {d.error && <div className="note bad" role="alert">{d.error}</div>}
      <div className="split">
        <form className="panel" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("sms-sender", "PUT", { ...form, sim: form.sim || null }); set({ password: "" }); await saved.reload(); return "Saved. Now send a test."; }); }}>
          <h2>Connection</h2>{note}
          <div className="form">
            <Field label="How SMS are sent"><Select value={form.way} disabled={!canEdit} onChange={(v) => set({ way: v })} options={ways} /></Field>
            {form.way === "phone" && <Field label="Address in the app" help="The local address the app shows, for example 192.168.1.20:8080"><input required disabled={!canEdit} value={form.address} onChange={(e) => set({ address: e.target.value })} /></Field>}
            {phone && <><Field label="User name in the app"><input required autoComplete="off" disabled={!canEdit} value={form.username} onChange={(e) => set({ username: e.target.value })} /></Field>
              <Field label="Password in the app" help={d.has_password ? "Saved. Leave empty to keep it." : undefined}><input type="password" autoComplete="new-password" required={!d.has_password} disabled={!canEdit} value={form.password} onChange={(e) => set({ password: e.target.value })} /></Field>
              <Field label="SIM card"><Select value={form.sim} disabled={!canEdit} empty="The phone's usual SIM" onChange={(v) => set({ sim: v })} options={[{ id: 1, name: "SIM 1" }, { id: 2, name: "SIM 2" }]} /></Field></>}
            {form.way !== "off" && <><Field label="Seconds between two SMS" help="A slow pace keeps the network from blocking the number."><input type="number" min="2" max="300" required disabled={!canEdit} value={form.pause} onChange={(e) => set({ pause: e.target.value })} /></Field>
              <Field label="Most SMS in one day" help="Protects your airtime."><input type="number" min="1" max="5000" required disabled={!canEdit} value={form.daily_limit} onChange={(e) => set({ daily_limit: e.target.value })} /></Field>
              <Field label="Send from hour"><input type="number" min="0" max="23" required disabled={!canEdit} value={form.from_hour} onChange={(e) => set({ from_hour: e.target.value })} /></Field>
              <Field label="Until hour"><input type="number" min="1" max="24" required disabled={!canEdit} value={form.to_hour} onChange={(e) => set({ to_hour: e.target.value })} /></Field>
              <label className="check wide"><input type="checkbox" disabled={!canEdit} checked={form.both_parents} onChange={(e) => set({ both_parents: e.target.checked })} />Send to both parents. Otherwise only the first guardian gets the SMS.</label></>}
          </div>
          {canEdit && <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Save</button>}
        </form>
        <div>
          <section className="panel"><h2>Now</h2><dl className="facts"><dt>Messenger program</dt><dd><Tag state={d.running ? "active" : "missing"}>{d.running ? "Running" : "Stopped"}</Tag></dd><dt>Connection</dt><dd><Tag state={d.ready ? "active" : "pending"}>{d.ready ? "Filled in" : "Not set"}</Tag></dd><dt>SMS waiting</dt><dd>{d.waiting}</dd><dt>Sent today</dt><dd>{d.sent_today} of {d.daily_limit}</dd></dl>
            {canEdit && d.ready && <form className="actions" style={{ marginTop: "1rem", alignItems: "end" }} onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("sms-sender/test", "POST", { to }); await saved.reload(); if (!r.ok) throw new Error(r.message); return r.message; }); }}><Field label="Your own number"><input required placeholder="0911223344" value={to} onChange={(e) => { setTo(e.target.value); setMessage(null); }} /></Field><button disabled={busy}>Send a test SMS</button></form>}</section>
          {phone && <section className="panel" style={{ marginTop: "1.25rem" }}><h2>Prepare the phone</h2><ol className="plain-list">
            <li>On an Android phone, install the free app SMS Gateway for Android (file app-release.apk from github.com/capcom6/android-sms-gateway, under Releases).</li>
            <li>Open the app and allow it to send SMS.</li>
            {form.way === "phone" ? <><li>Connect the phone to the same Wi-Fi as this computer.</li><li>In the app switch on Local Server, then press the button at the bottom so that it shows Online.</li><li>Copy the local address, the user name and the password from the app into this page.</li></> : <><li>In the app switch on Cloud Server, then press the button at the bottom so that it shows Online.</li><li>Copy the cloud user name and password from the app into this page. The text and the phone numbers then pass through the app maker's server.</li></>}
            <li>Switch off battery saving for the app, and keep the phone charged, connected and with airtime or an SMS package.</li>
            <li>Save here, then send a test SMS to yourself.</li></ol></section>}
        </div>
      </div>
    </>
  );
}
