"use client";

import { useParams } from "next/navigation";
import { StudentFees } from "@/components/student-fees";
import { Head } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function StudentFeesPage() {
  const { id } = useParams();
  const account = useApi(`fees/student/${id}`);
  const s = account.data?.student;
  return (
    <>
      <Head title={s?.name ?? "Student fees"} back={["/fees", "fees"]} note={s && `${s.student_no}${s.class ? `, ${s.class}` : ""}${s.guardian ? `, guardian: ${s.guardian}` : ""}`} />
      <StudentFees key={String(id)} student={String(id)} />
    </>
  );
}
