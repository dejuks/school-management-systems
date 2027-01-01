"use client";

import { useApi, type Data } from "@/lib/api";
import type { FieldSpec, Option } from "./ui";

export const SCHOOL_DEFAULT = { ownership: "private", from_level: 1, to_level: 8 };

/** Fields that the platform sets for a school. Waits for the lists. */
export function useSchoolFields(): FieldSpec[] | null {
  const options = useApi("network/options"), areas = useApi("areas");
  if (!options.data || !areas.data) return null;
  const woredas: Option[] = areas.data.filter((a: Data) => a.kind === "woreda").map((a: Data) => ({ id: a.id, name: `${a.full_name} (${a.urban ? "city" : "rural"})` })).sort((a: Option, b: Option) => a.name.localeCompare(b.name));
  return [
    { key: "name", label: "School name" }, { key: "code", label: "Code", help: "2 to 10 letters or numbers, for example BOKU1. Student numbers start with it." },
    { key: "ownership", label: "Owner", type: "select", options: options.data.ownership, value: SCHOOL_DEFAULT.ownership },
    { key: "from_level", label: "Lowest level", type: "select", options: options.data.levels, value: SCHOOL_DEFAULT.from_level },
    { key: "to_level", label: "Highest level", type: "select", options: options.data.levels, value: SCHOOL_DEFAULT.to_level },
    { key: "area", label: "Woreda", type: "select", options: woredas, help: "Not in the list? Add it under Places first." }, { key: "kebele", label: "Kebele", optional: true },
    { key: "phone", label: "Phone", optional: true }, { key: "email", label: "Email", type: "email", optional: true }, { key: "principal_name", label: "Principal's name", optional: true },
    { key: "founded", label: "Opened in (year)", type: "number", step: "1", optional: true }, { key: "latitude", label: "Latitude", type: "number", optional: true, help: "For example 8.541" }, { key: "longitude", label: "Longitude", type: "number", optional: true, help: "For example 39.268" },
  ];
}
