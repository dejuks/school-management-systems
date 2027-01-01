"use client";

import { useState } from "react";
import { num, useApi, type Data } from "@/lib/api";
import { THEMES } from "@/lib/themes";
import { Loading, Tag } from "./ui";

/** The logo, or the first letters of the school when it has none. */
export function Mark({ school }: { school: Data }) {
  const [missing, setMissing] = useState("");
  return school.logo && school.logo !== missing ? <img className="logo" src={school.logo} alt="" onError={() => setMissing(school.logo)} /> : <span className="badge-mark">{(school.code ?? school.name).slice(0, 2).toUpperCase()}</span>;
}

export function ThemePicker({ value, onPick, own, ownTheme }: { value: string; onPick: (id: string) => void; own?: string; ownTheme?: string }) {
  return (
    <div className="swatches" role="group" aria-label="Colour theme">
      {own && <button type="button" aria-pressed={value === ""} onClick={() => onPick("")}>{ownTheme ? <span className="strip">{(THEMES.find(([id]) => id === ownTheme) ?? THEMES[0])[2].map((c) => <i key={c} style={{ background: c }} />)}</span> : <span className="strip" style={{ gridTemplateColumns: "1fr", background: "var(--desk)" }} />}{own}</button>}
      {THEMES.map(([id, name, colours]) => <button type="button" key={id} aria-pressed={value === id} onClick={() => onPick(id)}><span className="strip">{colours.map((c) => <i key={c} style={{ background: c }} />)}</span>{name}</button>)}
    </div>
  );
}

/** Where the school is, on OpenStreetMap. */
export function Place({ latitude, longitude, name }: { latitude: Data; longitude: Data; name: string }) {
  const lat = Number(latitude), lon = Number(longitude);
  if (!latitude || !longitude || Number.isNaN(lat) || Number.isNaN(lon)) return <p className="quiet">The position on the map is not set yet.</p>;
  const d = 0.008;
  return (
    <>
      <iframe className="map" title={`Map: ${name}`} loading="lazy" src={`https://www.openstreetmap.org/export/embed.html?bbox=${lon - d}%2C${lat - d / 2}%2C${lon + d}%2C${lat + d / 2}&layer=mapnik&marker=${lat}%2C${lon}`} />
      <p style={{ margin: "0.5rem 0 0" }}><a href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=17/${lat}/${lon}`} target="_blank" rel="noreferrer">Open the map</a></p>
    </>
  );
}

/** A result the way its level is marked: 94, or A, or 94 (A). */
export function score(marking: string, total: Data, letter: string, status = "complete") {
  if (total === null || total === undefined) return status === "exempt" ? "EX" : "–";
  return marking === "letter" ? letter : marking === "both" ? `${num(total)} (${letter})` : num(total);
}
export const letterOf = (letters: Data[], value: Data) => (value === null || value === undefined ? "" : letters?.find((l) => Number(value) >= Number(l.min))?.letter ?? "");

/** Grade 6, Grade 8, Grade 12, then higher education. */
export function ExamPath({ student }: { student: string | number }) {
  const path = useApi(`exam-path/${student}`);
  const d = path.data;
  if (!d) return <Loading error={path.error} />;
  if (!d.steps.length) return <div className="panel">This school has no Grade 6, 8 or 12, so there is no public exam here.</div>;
  return (
    <>
      <ol className="stair">
        {d.steps.map((s: Data) => <li key={s.grade} className={s.status}><span className="quiet">{s.label}</span><b>{s.percent !== null ? `${num(s.percent)}%` : "–"}</b>
          {s.status ? <Tag state={s.status === "passed" ? "approved" : s.status === "failed" ? "missing" : "pending"}>{s.status_label}</Tag> : <span className="quiet">Not taken yet</span>}
          {s.year && <div className="quiet" style={{ marginTop: "0.4rem" }}>{s.year} E.C.{s.registration_no && `, number ${s.registration_no}`}</div>}</li>)}
        {d.steps.some((s: Data) => s.grade === 12) && <li className={d.next?.path ? "passed" : ""}><span className="quiet">After Grade 12</span><b style={{ fontSize: "1.15rem" }}>{d.next?.label || "Not decided yet"}</b>{d.next?.institution && <div>{d.next.institution}</div>}{d.next?.field_of_study && <div className="quiet">{d.next.field_of_study}</div>}</li>}
      </ol>
      {d.steps.filter((s: Data) => Object.keys(s.scores).length).map((s: Data) => (
        <section className="panel" key={s.grade}><h2>{s.label}, {s.year} E.C.</h2><div className="scroll"><table><thead><tr>{Object.keys(s.scores).map((k) => <th key={k} className="num">{k}</th>)}<th className="num">Total</th></tr></thead>
          <tbody><tr>{Object.values(s.scores).map((v, i) => <td key={i} className="num">{num(v)}</td>)}<td className="num"><b>{s.total !== null ? `${num(s.total)} of ${num(s.out_of)}` : "–"}</b></td></tr></tbody></table></div></section>
      ))}
    </>
  );
}
