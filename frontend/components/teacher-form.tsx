import type { Data } from "@/lib/api";
import type { FieldSpec } from "./ui";

export const EDUCATION = [["certificate", "Certificate"], ["diploma", "Diploma"], ["degree", "First degree"], ["masters", "Master's degree"], ["phd", "Doctorate"], ["other", "Other"]].map(([id, name]) => ({ id, name }));

export const PERSON: FieldSpec[] = [
  { key: "first_name", label: "First name" }, { key: "last_name", label: "Father's name" },
  { key: "sex", label: "Sex", type: "select", options: [{ id: "F", name: "Female" }, { id: "M", name: "Male" }] }, { key: "birth_date", label: "Birth date", type: "date", optional: true },
  { key: "phone", label: "Phone", optional: true }, { key: "email", label: "Email", type: "email", optional: true }, { key: "address", label: "Address", optional: true }, { key: "emergency_contact", label: "Emergency contact", optional: true, help: "Name and phone" },
];
export const teaching = (subjects?: Data[]): FieldSpec[] => [
  { key: "staff_no", label: "Teacher number", optional: true, help: "Empty: the system gives one." },
  { key: "education", label: "Education", type: "select", options: EDUCATION, optional: true }, { key: "field_of_study", label: "Field of study", optional: true }, { key: "graduated_from", label: "Graduated from", optional: true },
  { key: "licence_no", label: "Teaching licence number", optional: true }, { key: "experience_years", label: "Years of teaching before this school", type: "number", step: "1", value: 0 },
  { key: "joined_on", label: "First day in this school", type: "date", optional: true }, { key: "contract", label: "Contract", type: "select", value: "permanent", options: [{ id: "permanent", name: "Permanent" }, { id: "contract", name: "Contract" }, { id: "part_time", name: "Part time" }] },
  { key: "max_periods", label: "Most periods in a week", type: "number", step: "1", value: 30 }, { key: "subjects", label: "Subjects this teacher can teach", type: "multi", options: subjects },
];
/** An empty choice is text on the server, not null. */
export const clean = (body: Data) => ({ ...body, education: body.education ?? "" });
