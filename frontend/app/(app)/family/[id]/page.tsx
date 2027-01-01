"use client";

import { useParams } from "next/navigation";
import { ResultsView } from "@/components/results-view";
import { Journey } from "@/components/journey";
import { ExamPath } from "@/components/school-bits";
import { useSession } from "@/components/session";
import { StudentFees } from "@/components/student-fees";
import { Head, Loading, Tabs, useUrlState } from "@/components/ui";
import { useApi, type Data } from "@/lib/api";

export default function FamilyPage() {
  const { id } = useParams();
  const { has } = useSession();
  const { get, set } = useUrlState({ tab: "results" });
  const children = useApi("portal/children");
  if (!children.data) return <Loading error={children.error} />;
  const child = children.data.find((c: Data) => String(c.id) === id);
  if (!child) return <Loading error="You do not have access to this student's records." />;
  return (
    <>
      <Head title={child.full_name} back={["/", has("parent") ? "my children" : "home"]} note={`${child.student_no}, ${child.current?.section ?? child.current?.grade ?? "not enrolled"}`} />
      <Tabs items={[["results", "Results"], ["exams", "Grade 6, 8, 12 exams"], ["fees", "Fees"], ["way", "All grades"]]} value={get("tab")} onPick={(k) => set({ tab: k })} />
      {get("tab") === "fees" ? <StudentFees student={child.id} /> : get("tab") === "way" ? <Journey student={child.id} /> : get("tab") === "exams" ? <ExamPath student={child.id} /> : <ResultsView student={child.id} />}
    </>
  );
}
