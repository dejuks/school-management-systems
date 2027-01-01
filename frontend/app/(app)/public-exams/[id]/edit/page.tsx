"use client";

import { useParams } from "next/navigation";
import { ExamForm } from "@/components/exam-form";
import { Loading } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function EditExam() {
  const { id } = useParams();
  const exam = useApi(`public-exams/${id}`);
  return exam.data ? <ExamForm exam={exam.data} /> : <Loading error={exam.error} />;
}
