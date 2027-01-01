"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Data = any;

export class ApiError extends Error {
  constructor(message: string, public status: number, public data: Data) {
    super(message);
  }
}

function cookie(name: string) {
  return document.cookie.split("; ").find((c) => c.startsWith(name + "="))?.slice(name.length + 1) ?? "";
}

/** Turn Django's error shapes into one readable sentence. */
function messageOf(data: Data, status: number): string {
  if (typeof data === "string" && data && status < 500) return data.slice(0, 300);
  if (data && typeof data === "object" && status < 500) {
    if (data.detail) return Array.isArray(data.detail) ? data.detail.join(" ") : String(data.detail);
    const parts: string[] = [];
    const walk = (value: Data, label: string) => {
      if (typeof value === "string") parts.push(label ? `${label}: ${value}` : value);
      else if (Array.isArray(value)) value.forEach((v) => walk(v, label));
      else if (value && typeof value === "object")
        Object.entries(value).forEach(([k, v]) => walk(v, k === "non_field_errors" ? "" : words(k)));
    };
    walk(data, "");
    if (parts.length) return parts.join(" ");
  }
  if (status === 429) return "Too many requests. Wait a minute and try again.";
  return "The server could not complete this. Check that the backend is running, then try again.";
}

export const words = (key: string) => {
  const text = key.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export async function api(path: string, method = "GET", body?: Data): Promise<Data> {
  const form = body instanceof FormData;
  const headers: Record<string, string> = {};
  if (method !== "GET") {
    if (!cookie("csrftoken")) await fetch("/api/auth/csrf");
    headers["X-CSRFToken"] = cookie("csrftoken");
  }
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, { method, headers, body: form ? body : body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError("There is no connection to the server. Check your network and try again.", 0, null);
  }
  const text = await response.text();
  let data: Data = text;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {}
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("auth/") && !location.pathname.startsWith("/login")) {
      location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
    }
    throw new ApiError(messageOf(data, response.status), response.status, data);
  }
  return data;
}

/** Load data for a page. Pass null to wait. */
export function useApi(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data: Data; error: string }>({ path: null, data: null, error: "" });
  const latest = useRef(path);
  latest.current = path;
  const load = useCallback(async () => {
    if (!path) return;
    try {
      const data = await api(path);
      if (latest.current === path) setState({ path, data, error: "" });
    } catch (e) {
      if (latest.current === path) setState({ path, data: null, error: (e as Error).message });
    }
  }, [path]);
  useEffect(() => {
    load();
  }, [load]);
  const current = state.path === path;
  return { data: current ? state.data : null, error: current ? state.error : "", reload: load, loading: !!path && !current };
}

export const num = (value: Data) => (value === null || value === undefined || value === "" ? "" : String(Number(value)));
export const birr = (value: Data) => Number(value ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
/** One key per form, so a repeated click cannot save the same payment twice. */
export const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
export const query = (values: Record<string, Data>) => {
  const q = new URLSearchParams();
  Object.entries(values).forEach(([k, v]) => v !== "" && v !== null && v !== undefined && q.set(k, String(v)));
  const text = q.toString();
  return text ? `?${text}` : "";
};

/** Loads several lists at once, for the choices of a form. */
export function useOptions(paths: string[]) {
  const [lists, setLists] = useState<Record<string, Data[]>>({});
  const key = paths.join("|");
  useEffect(() => {
    let live = true;
    key.split("|").filter(Boolean).forEach((path) => api(path).then((rows) => {
      if (live) setLists((all) => ({ ...all, [path]: rows.map((r: Data) => ({ ...r, full_name: r.route_name ? `${r.route_name}: ${r.name}` : r.name })) }));
    }).catch(() => {}));
    return () => { live = false; };
  }, [key]);
  return lists;
}
