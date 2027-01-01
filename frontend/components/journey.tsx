"use client";

import { useSession } from "./session";
import { Loading, Tag } from "./ui";
import { birr, num, useApi, type Data } from "@/lib/api";

/** Nursery to Grade 12: every grade of the school, and what the records say about this student there. */
export function Journey({ student }: { student: number | string }) {
  const { date } = useSession();
  const way = useApi(`journey/${student}`);
  const d = way.data;
  if (!d) return <Loading error={way.error} />;
  const here = d.levels.findIndex((g: Data) => g.rows.some((r: Data) => r.status === "active"));
  return (
    <section className="panel"><h2>From {d.levels[0]?.name} to {d.levels.at(-1)?.name}</h2>
      <p><b>{d.done} of {d.levels.length} grades finished.</b> {d.student.status === "graduated" ? "This student has graduated." : here >= 0 ? `Now in ${d.levels[here].name}.` : ""}</p>
      <ol className="way">{d.levels.map((g: Data, i: number) => {
        const last = g.rows.at(-1), passed = g.rows.some((r: Data) => ["promoted", "conditional", "graduated"].includes(r.decision) && r.status === "completed");
        return (
          <li key={g.id} className={passed ? "done" : i === here ? "now" : ""}>
            <div><b>{g.name}</b>{g.exam && <small>Public exam</small>}{g.final && <small>Graduation</small>}</div>
            <div>{!last ? <span className="quiet">{i < here || d.student.status === "graduated" ? "Before this school" : "Not reached yet"}</span> : g.rows.map((r: Data) => (
              <div className="way-row" key={r.year}><span>{r.year}<small>{[r.section ?? "No section yet", r.stream].filter(Boolean).join(", ")}</small></span>
                <span>{r.average !== null && r.average !== undefined ? <>Average {num(r.average)}</> : "No yearly result yet"}{r.exam && <small>Public exam: {r.exam.label}{r.exam.percent !== null && `, ${num(r.exam.percent)}%`}{r.exam.path && `. ${r.exam.path}${r.exam.institution ? `, ${r.exam.institution}` : ""}`}</small>}</span>
                <span>{r.decision ? <Tag state={r.approved ? r.decision : "pending"}>{r.approved ? r.decision_label : `${r.decision_label}, not approved`}</Tag> : <Tag state={r.status}>{r.status_label}</Tag>}</span>
                <span>{r.fees && <>{r.fees.months > 0 && <>{r.fees.months_paid} of {r.fees.months} months paid</>}<small className={Number(r.fees.balance) > 0 ? "fail" : ""}>{Number(r.fees.balance) > 0 ? `${birr(r.fees.balance)} Birr to pay, next before ${date(r.fees.open[0].due_date)}` : `All fees paid, ${birr(r.fees.paid)} Birr`}</small></>}</span></div>))}</div>
          </li>);
      })}</ol>
    </section>
  );
}
