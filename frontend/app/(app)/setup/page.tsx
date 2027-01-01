"use client";

import { useEffect, useState } from "react";
import { NAV } from "@/components/nav";
import { Place, ThemePicker } from "@/components/school-bits";
import { useSession } from "@/components/session";
import { Field, fromForm, Head, Inputs, Loading, Records, Select, Tag, toForm, useAction, useUrlState, type FieldSpec } from "@/components/ui";
import { api, num, query, useApi, type Data } from "@/lib/api";

const TABS = [["school", "School profile"], ["years", "Years and terms"], ["grades", "Levels and marking"], ["subjects", "Subjects"], ["curriculum", "Curriculum"], ["sections", "Sections"], ["teachers", "Classes and teachers"], ["plan", "Assessment plan"], ["scale", "Grading scale"], ["promotion", "Promotion rules"], ["groups", "Student groups"], ["modules", "Menu"]];
const yes = (v: boolean) => (v ? "Yes" : "No");

function School() {
  const { refresh } = useSession();
  const school = useApi("school");
  const { busy, run, note } = useAction();
  const [values, setValues] = useState<Data>(null);
  const pick = (rows: string[][]) => rows.map(([id, name]) => ({ id, name }));
  const about: FieldSpec[] = [
    { key: "name", label: "School name" }, { key: "motto", label: "Motto", optional: true },
    { key: "kebele", label: "Kebele", optional: true }, { key: "founded", label: "Opened in (year)", type: "number", step: "1", optional: true },
    { key: "phone", label: "Phone", optional: true }, { key: "email", label: "Email", type: "email", optional: true }, { key: "principal_name", label: "Principal's name", optional: true, help: "Printed under the signature line." },
  ];
  const options = useApi("network/options");
  const levels: FieldSpec[] = [
    { key: "from_level", label: "Lowest level", type: "select", options: options.data?.levels ?? [], help: "For example LKG, or Grade 1." }, { key: "to_level", label: "Highest level", type: "select", options: options.data?.levels ?? [], help: "Students who pass it complete your school." },
  ];
  const position: FieldSpec[] = [{ key: "latitude", label: "Latitude", type: "number", optional: true, help: "For example 8.541" }, { key: "longitude", label: "Longitude", type: "number", optional: true, help: "For example 39.268" }];
  const policy: FieldSpec[] = [
    { key: "calendar", label: "Show dates in", type: "select", options: pick([["both", "Both calendars"], ["ethiopian", "Ethiopian calendar"], ["gregorian", "Gregorian calendar"]]) },
    { key: "absent_policy", label: "Absent from an assessment", type: "select", options: pick([["incomplete", "Result stays incomplete until a make-up mark"], ["zero", "Counts as zero"]]) },
    { key: "tie_handling", label: "Equal averages in the ranking", type: "select", options: pick([["competition", "1, 1, 3"], ["dense", "1, 1, 2"]]) },
    { key: "decimals", label: "Decimals in results", type: "select", options: [0, 1, 2].map((n) => ({ id: n, name: String(n) })) },
    { key: "attendance_edit_days", label: "Days a teacher can change attendance", type: "number", step: "1" },
    { key: "library_days", label: "Library loan (days)", type: "number", step: "1" }, { key: "library_max_loans", label: "Books per student", type: "number", step: "1" }, { key: "library_fine", label: "Library fine per day late (Birr)", type: "number" },
    { key: "late_after", label: "Students are late after", type: "time", help: "Used when ID cards are scanned." },
    { key: "pension_staff", label: "Pension paid by staff (%)", type: "number" }, { key: "pension_employer", label: "Pension paid by the school (%)", type: "number" }, { key: "pension_before_tax", label: "Take the pension off before income tax", type: "checkbox", help: "Ask your tax office which way applies to you." },
    { key: "show_rank", label: "Show ranks", type: "checkbox" }, { key: "accept_applications", label: "Accept online applications", type: "checkbox" },
  ];
  useEffect(() => { if (school.data) setValues({ ...toForm([...about, ...levels, ...position, ...policy], school.data), theme: school.data.theme }); }, [school.data]);
  if (!values) return <Loading error={school.error} />;
  return (
    <>
    <Logo logo={school.data?.logo} reload={async () => { await school.reload(); await refresh(); }} />
    <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("school", "PATCH", { ...fromForm([...about, ...levels, ...position, ...policy], values), theme: values.theme }); await school.reload(); await refresh(); return "Saved. New rules apply to results that are not published yet."; }); }}>
      <fieldset><legend>About the school</legend>
        <dl className="facts" style={{ marginBottom: "1.25rem" }}><dt>Code</dt><dd>{school.data?.code}</dd><dt>Owner</dt><dd>{school.data?.ownership_label}</dd><dt>Woreda</dt><dd>{school.data?.area_name || "Not set yet. The platform administrator sets it."}</dd></dl>
        <div className="form"><Inputs fields={about} values={values} onChange={setValues} /></div></fieldset>
      <fieldset><legend>Levels you teach</legend><p>New levels get their usual Ethiopian subjects and rules. A level that already has records stays, also when you leave it out.</p><div className="form"><Inputs fields={levels} values={values} onChange={setValues} /></div></fieldset>
      <fieldset><legend>Colours</legend><p>Everyone in the school sees these, until they choose their own.</p><ThemePicker value={values.theme} onPick={(id) => setValues({ ...values, theme: id })} /></fieldset>
      <fieldset><legend>Place on the map</legend>
        <div className="form" style={{ marginBottom: "0.75rem" }}><Inputs fields={position} values={values} onChange={setValues} /></div>
        <button type="button" style={{ marginBottom: "1rem" }} onClick={() => run(() => new Promise((done, stop) => navigator.geolocation ? navigator.geolocation.getCurrentPosition((p) => { setValues({ ...values, latitude: p.coords.latitude.toFixed(6), longitude: p.coords.longitude.toFixed(6) }); done("Position found. Check the map, then save."); }, () => stop(new Error("The browser did not give a position. Type the numbers instead.")), { enableHighAccuracy: true, timeout: 15000 }) : stop(new Error("This browser cannot find a position. Type the numbers instead."))))}>Use my position now</button>
        <Place latitude={values.latitude} longitude={values.longitude} name={values.name} /></fieldset>
      <fieldset><legend>Rules</legend><div className="form"><Inputs fields={policy} values={values} onChange={setValues} /></div></fieldset>
      {note}
      <button className="main-button" disabled={busy}>Save</button>
    </form>
    </>
  );
}

function Logo({ logo, reload }: { logo: string | null; reload: () => Promise<void> }) {
  const { busy, run, note } = useAction();
  const send = (file?: File) => file && run(async () => { const body = new FormData(); body.append("logo", file); await api("school/logo", "POST", body); await reload(); return "The logo is saved. It prints on report cards, certificates and ID cards."; });
  return (
    <section className="panel"><h2>Logo</h2>{note}
      <div className="actions" style={{ gap: "1.25rem" }}>{logo ? <img className="logo-big" src={logo} alt="Logo of the school" /> : <span className="no-logo">No logo yet</span>}
        <div><Field label={logo ? "Choose another logo" : "Choose a logo"} help="JPG or PNG, up to 2 MB. A square picture looks best."><input type="file" accept=".jpg,.jpeg,.png" disabled={busy} onChange={(e) => { send(e.target.files?.[0]); e.target.value = ""; }} /></Field>
          {logo && <button type="button" className="danger" style={{ marginTop: "0.75rem" }} disabled={busy} onClick={() => confirm("Remove the logo?") && run(async () => { await api("school/logo", "DELETE"); await reload(); return "Removed."; })}>Remove logo</button>}</div></div></section>
  );
}

function FillYear({ year }: { year: Data }) {
  const { busy, run, note } = useAction();
  return (
    <section className="panel"><h2>Usual Ethiopian subjects and rules</h2>{note}
      <p>For {year.name}: adds the usual subjects to every level that has none, the letters and observation for kindergarten, and the exam rule for Grades 6 and 8. What you already have is not changed. Compare the subjects with the present list of your education bureau.</p>
      <button disabled={busy} onClick={() => run(async () => { const r = await api("school/fill", "POST", { year: year.id }); return r.added ? `${r.added} subjects were added to the curriculum.` : "Every level already has its subjects. Missing rules were added."; })}>Add what is missing</button></section>
  );
}

function Years() {
  const { date, refresh } = useSession();
  const { get, set } = useUrlState();
  const years = useApi("years");
  const scales = useApi("grading-scales");
  const { busy, run, note } = useAction();
  const [copy, setCopy] = useState<Data>(null);
  const scaleOptions = scales.data?.map((s: Data) => ({ id: s.id, name: s.name }));
  const act = (work: () => Promise<string>) => run(async () => { const text = await work(); await years.reload(); await refresh(); return text; });
  if (!years.data) return <Loading error={years.error} />;
  const termYear = get("year") || String(years.data[0]?.id ?? "");
  if (copy) return (
    <form className="sheet" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`years/${copy.id}/copy`, "POST", copy); setCopy(null); return `${copy.name} is ready. Check its term dates below.`; }); }}>
      <h2>Create the next year from {copy.from}</h2>{note}
      <p>Terms, sections, curriculum, assessment plan and promotion rules are copied. Students are not: they move with Promotion.</p>
      <div className="form">
        <Field label="Name"><input required placeholder="2020 E.C." value={copy.name} onChange={(e) => setCopy({ ...copy, name: e.target.value })} /></Field>
        <Field label="First day"><input type="date" required value={copy.start_date} onChange={(e) => setCopy({ ...copy, start_date: e.target.value })} /></Field>
        <Field label="Last day"><input type="date" required value={copy.end_date} onChange={(e) => setCopy({ ...copy, end_date: e.target.value })} /></Field>
        <label className="check wide"><input type="checkbox" checked={copy.copy_teachers} onChange={(e) => setCopy({ ...copy, copy_teachers: e.target.checked })} />Keep the same teachers</label>
        <label className="check wide"><input type="checkbox" checked={copy.copy_fees} onChange={(e) => setCopy({ ...copy, copy_fees: e.target.checked })} />Copy the fees with the same prices: registration, every month and others. You can change them before they are billed.</label>
      </div>
      <div className="actions" style={{ marginTop: "1rem" }}><button className="main-button" disabled={busy}>Create year</button><button type="button" onClick={() => setCopy(null)}>Cancel</button></div>
    </form>
  );
  const editing = get("edit"), termEditing = get("term");
  return (
    <>
      {note}
      {!termEditing && <Records path="years" onSaved={refresh} title="Academic years" singular="academic year"
        fields={[{ key: "name", label: "Name", help: "For example 2019 E.C." }, { key: "start_date", label: "First day", type: "date" }, { key: "end_date", label: "Last day", type: "date" }, { key: "grading_scale", label: "Grading scale", type: "select", options: scaleOptions }]}
        columns={[
          { label: "Year", show: (y) => <b>{y.name}</b> }, { label: "From", show: (y) => date(y.start_date) }, { label: "To", show: (y) => date(y.end_date) }, { label: "Status", show: (y) => <Tag state={y.status} /> },
          { label: "Actions", show: (y) => <span className="actions">
            {y.status === "planned" && <button disabled={busy} onClick={() => act(async () => { await api(`years/${y.id}/activate`, "POST", {}); return `${y.name} is active.`; })}>Start year</button>}
            {y.status === "active" && <button disabled={busy} onClick={() => confirm(`Close ${y.name}? Its records become read-only.`) && act(async () => { await api(`years/${y.id}/close`, "POST", {}); return `${y.name} is closed.`; })}>Close year</button>}
            <button disabled={busy} onClick={() => setCopy({ id: y.id, from: y.name, name: "", start_date: "", end_date: "", copy_teachers: true, copy_fees: true })}>Copy to next year</button></span> },
        ]} />}
      {!editing && !termEditing && years.data.length > 0 && <div className="filters"><Field label="Terms of"><Select value={termYear} onChange={(v) => set({ year: v })} options={years.data} /></Field></div>}
      {termYear && !editing && <Terms year={termYear} onChange={refresh} />}
    </>
  );
}

function Terms({ year, onChange }: { year: string; onChange: () => Promise<void> }) {
  const { date } = useSession();
  return (
      <Records path="terms" slot="term" onSaved={onChange} params={`?year=${year}`} title="Terms" singular="term" help="The shares of all terms must add up to 100%. Close a term to stop mark entry."
        prepare={() => ({ year: Number(year) })}
        fields={[{ key: "name", label: "Name", help: "For example Semester 1" }, { key: "sequence", label: "Order", type: "number", step: "1", value: 1 }, { key: "start_date", label: "First day", type: "date" }, { key: "end_date", label: "Last day", type: "date" }, { key: "weight", label: "Share of the year (%)", type: "number", value: 50 }, { key: "status", label: "Mark entry", type: "select", value: "open", options: [{ id: "open", name: "Open" }, { id: "closed", name: "Closed" }] }]}
        columns={[{ label: "Term", show: (r) => r.name }, { label: "From", show: (r) => date(r.start_date) }, { label: "To", show: (r) => date(r.end_date) }, { label: "Share", num: true, show: (r) => `${num(r.weight)}%` }, { label: "Mark entry", show: (r) => <Tag state={r.status} /> }]} />
  );
}

function Scale() {
  const scales = useApi("grading-scales");
  const { busy, run, note } = useAction();
  const [form, setForm] = useState<Data>(null);
  if (!scales.data) return <Loading error={scales.error} />;
  if (form) {
    const band = (i: number, change: Data) => setForm({ ...form, bands: form.bands.map((b: Data, j: number) => (i === j ? { ...b, ...change } : b)) });
    return (
      <form className="sheet" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(form.id ? `grading-scales/${form.id}` : "grading-scales", form.id ? "PATCH" : "POST", form); await scales.reload(); setForm(null); return "Saved."; }); }}>
        <h2>{form.id ? "Change grading scale" : "Add grading scale"}</h2>{note}
        <div className="form"><Field label="Name"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field><Field label="Pass mark"><input type="number" step="any" min="0" max="100" required value={form.pass_mark} onChange={(e) => setForm({ ...form, pass_mark: e.target.value })} /></Field></div>
        <table style={{ margin: "1rem 0" }}><thead><tr><th>Grade</th><th>From score</th><th>Point</th><th>Remark</th><th /></tr></thead>
          <tbody>{form.bands.map((b: Data, i: number) => <tr key={i}>
            <td><input aria-label="Grade" required size={5} value={b.letter} onChange={(e) => band(i, { letter: e.target.value })} /></td><td><input aria-label="From score" required type="number" step="any" min="0" max="100" value={b.min_score} onChange={(e) => band(i, { min_score: e.target.value })} /></td>
            <td><input aria-label="Point" required type="number" step="any" min="0" value={b.point} onChange={(e) => band(i, { point: e.target.value })} /></td><td><input aria-label="Remark" value={b.remark} onChange={(e) => band(i, { remark: e.target.value })} /></td>
            <td><button type="button" className="plain" onClick={() => setForm({ ...form, bands: form.bands.filter((_: Data, j: number) => j !== i) })}>Remove</button></td></tr>)}</tbody></table>
        <div className="actions"><button type="button" onClick={() => setForm({ ...form, bands: [...form.bands, { letter: "", min_score: "", point: 0, remark: "" }] })}>Add grade</button><button className="main-button" disabled={busy}>Save</button><button type="button" onClick={() => setForm(null)}>Cancel</button></div>
      </form>
    );
  }
  return (
    <>
      <div className="head"><div><h2 style={{ margin: 0 }}>Grading scales</h2><p>Your school decides the scale. A scale is frozen once published results use it: copy it to change it for a later year.</p></div>
        <button className="main-button" onClick={() => setForm({ name: "", pass_mark: 50, bands: [{ letter: "", min_score: 0, point: 0, remark: "" }] })}>Add grading scale</button></div>
      {note}
      <div className="columns">{scales.data.map((s: Data) => <section className="sheet" key={s.id}><h2>{s.name} {s.in_use && <Tag state="closed">In use, frozen</Tag>}</h2><p>Pass mark {num(s.pass_mark)}</p>
        <table><thead><tr><th>Grade</th><th className="num">From</th><th className="num">Point</th><th>Remark</th></tr></thead><tbody>{s.bands.map((b: Data) => <tr key={b.min_score}><td>{b.letter}</td><td className="num">{num(b.min_score)}</td><td className="num">{num(b.point)}</td><td>{b.remark}</td></tr>)}</tbody></table>
        <div className="actions" style={{ marginTop: "1rem" }}>{!s.in_use && <button onClick={() => setForm(s)}>Change</button>}<button onClick={() => setForm({ ...s, id: undefined, name: `${s.name} (copy)` })}>Copy</button></div></section>)}</div>
    </>
  );
}

export default function Setup() {
  const { t, years } = useSession();
  const { get, set } = useUrlState({ tab: "school" });
  const tab = get("tab");
  const year = years.find((y) => String(y.id) === get("year")) ?? years.find((y) => y.status === "active") ?? years[0];
  const yearly = ["curriculum", "sections", "teachers", "plan", "promotion"].includes(tab);
  const q = year ? `?year=${year.id}` : "";
  const grades = useApi("grade-levels"), streams = useApi("streams"), subjects = useApi("subjects");
  const scales = useApi(tab === "grades" ? "grading-scales" : null);
  const campuses = useApi(tab === "sections" ? "campuses" : null);
  const teachers = useApi(["sections", "teachers"].includes(tab) ? "teachers" : null);
  const sections = useApi(tab === "teachers" && year ? `sections${q}` : null);
  const section = sections.data?.find((s: Data) => String(s.id) === get("section")) ?? sections.data?.[0];
  const curriculum = useApi(tab === "teachers" && section ? `curriculum${query({ year: year.id, grade_level: section.grade_level })}` : null);
  const { busy, run, note } = useAction();
  const [version, setVersion] = useState(0);
  const people = teachers.data?.map((u: Data) => ({ id: u.user, name: u.name }));
  const inYear = () => ({ year: year.id });
  const editable = year?.status !== "closed";
  return (
    <>
      <Head title={t("School setup")} />
      <div className="tabs">{TABS.map(([k, v]) => <button key={k} aria-pressed={tab === k} onClick={() => set({ tab: k, edit: null, term: null })}>{v}</button>)}</div>
      {yearly && !year && <div className="note warn">Create an academic year first.</div>}
      {yearly && year && !get("edit") && <div className="filters"><Field label="Academic year"><Select value={year.id} onChange={(v) => set({ year: v, section: null })} options={years} /></Field>
        {tab === "teachers" && <Field label="Section"><Select value={section?.id} onChange={(v) => set({ section: v })} options={(sections.data ?? []).map((s: Data) => ({ id: s.id, name: s.label }))} /></Field>}</div>}
      {tab === "school" && <School />}
      {tab === "years" && <Years />}
      {tab === "scale" && <Scale />}
      {tab === "groups" && <><Records path="student-categories" slot="category" title="Student categories" singular="category" fields={[{ key: "name", label: "Name", help: "For example Boarding student" }]} columns={[{ label: "Category", show: (r) => r.name }]} />
        <Records path="houses" slot="house" title="Houses" singular="house" fields={[{ key: "name", label: "Name" }]} columns={[{ label: "House", show: (r) => r.name }]} /></>}
      {tab === "modules" && <MenuChoice />}
      {tab === "grades" && <>
        <Records path="grade-levels" title="Levels" singular="level" help="Choose how each level is marked. Ethiopian practice: numbers such as 94 in Grades 1 to 12, letters in LKG and UKG." split={false} fields={[{ key: "name", label: "Name" }, { key: "order", label: "Order", type: "number", step: "1", help: "LKG is -1, UKG is 0, then 1 to 12. Students are promoted to the next number." }, { key: "marking", label: "Results are shown as", type: "select", value: "number", options: [{ id: "number", name: "Numbers: 94" }, { id: "letter", name: "Letters: A, B, C" }, { id: "both", name: "Numbers and letters: 94 (A)" }] }, { key: "grading_scale", label: "Own grading scale", type: "select", optional: true, options: scales.data ?? [], help: "None: the scale of the school year." }, { key: "uses_streams", label: "Students choose a stream", type: "checkbox" }, { key: "is_final", label: "Final grade: students who pass graduate", type: "checkbox" }]}
          columns={[{ label: "Order", num: true, show: (r) => r.order }, { label: "Level", show: (r) => <b>{r.name}</b> }, { label: "Results", show: (r) => r.marking_label }, { label: "Scale", show: (r) => r.scale_name ?? "Of the year" }, { label: "Streams", show: (r) => yes(r.uses_streams) }, { label: "Final grade", show: (r) => yes(r.is_final) }]} />
        {!get("edit") && year && editable && <FillYear year={year} />}
        {!get("edit") && <StreamList />}
      </>}
      {tab === "subjects" && <Records path="subjects" title="Subjects" singular="subject" fields={[{ key: "name", label: "Name" }, { key: "code", label: "Short code" }, { key: "department", label: "Department", optional: true }]}
        columns={[{ label: "Subject", show: (r) => r.name }, { label: "Code", show: (r) => r.code }, { label: "Department", show: (r) => r.department }]} />}
      {tab === "curriculum" && year && <Records key={year.id} path="curriculum" params={q} editable={editable} title={`Curriculum, ${year.name}`} singular="subject in a grade" help="Which subjects each grade learns, and how much each one counts." prepare={inYear}
        fields={[{ key: "grade_level", label: "Grade", type: "select", options: grades.data }, { key: "subject", label: "Subject", type: "select", options: subjects.data }, { key: "stream", label: "Only for stream", type: "select", optional: true, options: streams.data }, { key: "weekly_periods", label: "Periods per week", type: "number", step: "1", value: 4 }, { key: "credit", label: "Weight in the average", type: "number", value: 1, help: "Use 1 for all subjects if they count equally." }, { key: "mandatory", label: "Every student takes it", type: "checkbox", value: true, help: "Leave empty for an elective." }, { key: "counts_in_average", label: "Counts in the average", type: "checkbox", value: true }]}
        columns={[{ label: "Grade", show: (r) => r.grade_name }, { label: "Subject", show: (r) => r.subject_name }, { label: "Stream", show: (r) => r.stream_name }, { label: "Periods", num: true, show: (r) => r.weekly_periods }, { label: "Weight", num: true, show: (r) => num(r.credit) }, { label: "Required", show: (r) => yes(r.mandatory) }, { label: "In average", show: (r) => yes(r.counts_in_average) }]} />}
      {tab === "sections" && year && <Records key={year.id} path="sections" params={q} editable={editable} title={`Sections, ${year.name}`} singular="section" prepare={inYear}
        fields={[{ key: "grade_level", label: "Grade", type: "select", options: grades.data }, { key: "name", label: "Name", help: "For example A" }, { key: "stream", label: "Stream", type: "select", optional: true, options: streams.data }, { key: "campus", label: "Campus", type: "select", optional: true, options: campuses.data }, { key: "capacity", label: "Capacity", type: "number", step: "1", value: 50 }, { key: "shift", label: "Shift", type: "select", value: "full", options: [{ id: "full", name: "Full day" }, { id: "morning", name: "Morning" }, { id: "afternoon", name: "Afternoon" }] }, { key: "room", label: "Room", optional: true }, { key: "homeroom_teacher", label: "Homeroom teacher", type: "select", optional: true, options: people }]}
        columns={[{ label: "Section", show: (r) => <b>{r.label}</b> }, { label: "Students", num: true, show: (r) => `${r.students} of ${r.capacity}` }, { label: "Homeroom teacher", show: (r) => r.homeroom_name ?? "None" }, { label: "Room", show: (r) => r.room }, { label: "Campus", show: (r) => r.campus_name }]} />}
      {tab === "teachers" && year && (section ? <>{note}<Records key={`${section.id}-${version}`} path="assignments" params={`?section=${section.id}`} editable={editable} title={`Teachers of ${section.label}`} singular="subject teacher" prepare={() => ({ section: section.id })}
        extra={editable && <button disabled={busy} onClick={() => run(async () => { const r = await api("assignments/fill", "POST", { section: section.id }); setVersion(version + 1); return r.added ? `${r.added} subjects added. Now choose their teachers.` : "This section already has every subject of its curriculum."; })}>Add all subjects of this grade</button>}
        fields={[{ key: "curriculum", label: "Subject", type: "select", options: curriculum.data?.map((c: Data) => ({ id: c.id, name: c.subject_name })) }, { key: "teacher", label: "Teacher", type: "select", optional: true, options: people }]}
        columns={[{ label: "Subject", show: (r) => r.subject_name }, { label: "Teacher", show: (r) => r.teacher_name ?? <span className="fail">No teacher</span> }]} /></> : <div className="sheet">Create sections first.</div>)}
      {tab === "plan" && year && <Records key={year.id} path="assessment-types" params={q} editable={editable} title={`Assessment plan, ${year.name}`} singular="assessment" help="The weights must add up to 100%. A plan for one grade or subject replaces the school-wide plan there, so give it all its lines." prepare={inYear}
        fields={[{ key: "name", label: "Name", help: "For example Mid exam" }, { key: "kind", label: "Type", type: "select", options: [["test", "Test"], ["quiz", "Quiz"], ["assignment", "Assignment"], ["project", "Project"], ["practical", "Practical"], ["participation", "Class work"], ["mid", "Mid exam"], ["final", "Final exam"]].map(([id, name]) => ({ id, name })) }, { key: "max_mark", label: "Marked out of", type: "number" }, { key: "weight", label: "Weight (%)", type: "number" }, { key: "sequence", label: "Order", type: "number", step: "1", value: 1 }, { key: "grade_level", label: "Only for grade", type: "select", optional: true, options: grades.data }, { key: "subject", label: "Only for subject", type: "select", optional: true, options: subjects.data }]}
        columns={[{ label: "Assessment", show: (r) => r.name }, { label: "Out of", num: true, show: (r) => num(r.max_mark) }, { label: "Weight", num: true, show: (r) => `${num(r.weight)}%` }, { label: "Applies to", show: (r) => [r.grade_name, r.subject_name].filter(Boolean).join(", ") || "Whole school" }]} />}
      {tab === "promotion" && year && <Records key={year.id} path="promotion-rules" params={q} editable={editable} title={`Promotion rules, ${year.name}`} singular="promotion rule" help="These are your school's own rules. A rule for one grade replaces the general rule there." prepare={inYear}
        fields={[{ key: "grade_level", label: "Only for grade", type: "select", optional: true, options: grades.data }, { key: "min_average", label: "Lowest average", type: "number", value: 50 }, { key: "max_failed", label: "Failed subjects allowed", type: "number", step: "1", value: 2 }, { key: "min_attendance", label: "Lowest attendance (%)", type: "number", value: 75 }, { key: "allow_conditional", label: "Allow promotion on condition", type: "checkbox", value: true }, { key: "conditional_min_average", label: "Lowest average on condition", type: "number", value: 45 }, { key: "conditional_max_failed", label: "Failed subjects on condition", type: "number", step: "1", value: 3 }, { key: "automatic", label: "Promote every student", type: "checkbox", help: "For example in the first grades." }, { key: "needs_exam", label: "Must pass the Grade 6, 8 or 12 exam", type: "checkbox", help: "Only for a rule of one of these grades." }, { key: "must_pass", label: "Subjects a student must pass", type: "multi", options: subjects.data }]}
        columns={[{ label: "Applies to", show: (r) => r.grade_name ?? "All other grades" }, { label: "Average", num: true, show: (r) => (r.automatic ? "Everyone" : num(r.min_average)) }, { label: "Failed allowed", num: true, show: (r) => r.max_failed }, { label: "Attendance", num: true, show: (r) => `${num(r.min_attendance)}%` }, { label: "Public exam", show: (r) => (r.needs_exam ? "Must pass" : "") }, { label: "On condition", show: (r) => (r.allow_conditional ? `${num(r.conditional_min_average)}, up to ${r.conditional_max_failed} failed` : "No") }]} />}
    </>
  );
}

function MenuChoice() {
  const { school, refresh } = useSession();
  const { busy, run, note } = useAction();
  const [hidden, setHidden] = useState<string[]>(school.hidden_modules);
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("school", "PATCH", { hidden_modules: hidden }); await refresh(); return "Saved."; }); }}>
      <h2>Modules in the menu</h2>{note}<p>Clear the modules that your school does not use. Their records stay.</p>
      <div className="form">{NAV.filter((g) => !["Home", "Administration"].includes(g.label)).map((g) => <label className="check" key={g.label}><input type="checkbox" checked={!hidden.includes(g.label)} onChange={(e) => setHidden(e.target.checked ? hidden.filter((x) => x !== g.label) : [...hidden, g.label])} />{g.label}</label>)}</div>
      <button className="main-button" style={{ marginTop: "1rem" }} disabled={busy}>Save</button>
    </form>
  );
}

function StreamList() {
  const streams = useApi("streams");
  const { busy, run, note } = useAction();
  const [name, setName] = useState("");
  return (
    <section className="sheet"><h2>Streams</h2>{note}
      <p>{streams.data?.map((s: Data) => s.name).join(", ") || "No streams yet."}</p>
      <form className="filters" style={{ margin: 0 }} onSubmit={(e) => { e.preventDefault(); run(async () => { await api("streams", "POST", { name }); setName(""); await streams.reload(); return "Stream added."; }); }}><Field label="New stream"><input required value={name} onChange={(e) => setName(e.target.value)} /></Field><button disabled={busy}>Add stream</button></form>
    </section>
  );
}
