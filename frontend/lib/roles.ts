import type { FieldSpec } from "@/components/ui";

export const ROLES = [
  { id: "admin", name: "System administrator" }, { id: "principal", name: "Principal" }, { id: "director", name: "Academic director" },
  { id: "registrar", name: "Registrar" }, { id: "teacher", name: "Teacher" }, { id: "accountant", name: "Accountant" }, { id: "receptionist", name: "Receptionist" }, { id: "librarian", name: "Librarian" }, { id: "auditor", name: "Auditor (read only)" },
  { id: "parent", name: "Parent or guardian" }, { id: "student", name: "Student" },
];

export const USER_FIELDS: FieldSpec[] = [
  { key: "first_name", label: "First name" }, { key: "last_name", label: "Father's name" }, { key: "username", label: "Username", help: "Used to sign in. No spaces." },
  { key: "phone", label: "Phone", optional: true }, { key: "email", label: "Email", type: "email", optional: true }, { key: "staff_no", label: "Staff number", optional: true },
  { key: "roles", label: "Roles", type: "multi", options: ROLES, help: "Give only the roles this person needs." },
];
