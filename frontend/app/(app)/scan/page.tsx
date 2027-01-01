"use client";

import { useEffect, useRef, useState } from "react";
import { Field, Head, Tag } from "@/components/ui";
import { api, type Data } from "@/lib/api";

/** Works with a USB card reader (it types the code and Enter), by hand, or with the phone camera where the browser can read QR codes. */
export default function Scan() {
  const [code, setCode] = useState(""), [rows, setRows] = useState<Data[]>([]), [camera, setCamera] = useState(false), [can, setCan] = useState(false), [error, setError] = useState("");
  const video = useRef<HTMLVideoElement>(null), last = useRef({ code: "", at: 0 });
  useEffect(() => setCan("BarcodeDetector" in window && !!navigator.mediaDevices), []);
  const send = async (text: string) => {
    const value = text.trim();
    if (!value || (last.current.code === value && Date.now() - last.current.at < 4000)) return;
    last.current = { code: value, at: Date.now() };
    try { const r = await api("attendance/scan", "POST", { code: value }); setRows((all) => [{ ...r, key: Date.now() }, ...all].slice(0, 30)); }
    catch (e) { setRows((all) => [{ key: Date.now(), name: (e as Error).message, error: true }, ...all].slice(0, 30)); }
  };
  useEffect(() => {
    if (!camera) return;
    let stream: MediaStream | null = null, live = true, timer: ReturnType<typeof setTimeout>;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (!live || !video.current) return stream.getTracks().forEach((t) => t.stop());
        video.current.srcObject = stream;
        await video.current.play();
        const reader = new (window as Data).BarcodeDetector({ formats: ["qr_code"] });
        const look = async () => {
          if (!live) return;
          const found = await reader.detect(video.current).catch(() => []);
          if (found[0]) await send(found[0].rawValue);
          timer = setTimeout(look, 300);
        };
        look();
      } catch { setError("The camera could not be opened. Allow it in the browser, or type the number."); setCamera(false); }
    })();
    return () => { live = false; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()); };
  }, [camera]);
  return (
    <>
      <Head title="Scan ID cards" note="Students are marked present, or late after the time in School settings." />
      <div className="split">
        <section className="panel"><h2>Card</h2>{error && <div className="note bad" role="alert">{error}</div>}
          <form onSubmit={(e) => { e.preventDefault(); send(code); setCode(""); }}><Field label="Student number" help="A card reader fills this in by itself."><input autoFocus autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} /></Field><button className="main-button" style={{ marginTop: "0.8rem" }}>Record</button></form>
          {can ? <p style={{ marginTop: "1rem" }}><button onClick={() => { setError(""); setCamera(!camera); }}>{camera ? "Stop the camera" : "Use the camera"}</button></p> : <p className="quiet" style={{ marginTop: "1rem" }}>To scan with a camera, open this page in Chrome on an Android phone over https.</p>}
          {camera && <video ref={video} muted playsInline style={{ width: "100%", background: "#000" }} />}</section>
        <section className="panel" aria-live="polite"><h2>Last scans</h2>{!rows.length && <p>Nothing scanned yet.</p>}{rows.map((r) => <div key={r.key} className="tools" style={{ margin: 0, padding: "0.5rem 0", borderBottom: "1px solid var(--rule)" }}><span className={r.error ? "fail" : ""}><b>{r.name}</b> {r.section}</span>{!r.error && <span>{r.time} <Tag state={r.status}>{r.new ? undefined : `Already ${r.status}`}</Tag></span>}</div>)}</section>
      </div>
    </>
  );
}
