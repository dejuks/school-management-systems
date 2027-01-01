/** The five colour themes. Colours live in globals.css under html[data-theme]. */
export const THEMES: [id: string, name: string, colours: [string, string, string]][] = [
  ["indigo", "Simien indigo", ["#1c2a7a", "#2f49c4", "#f5a300"]],
  ["teal", "Lake Tana teal", ["#00454f", "#00767f", "#ff7f32"]],
  ["plum", "Jacaranda purple", ["#4a1566", "#7d2fa6", "#f2b01e"]],
  ["coral", "Awash sunset", ["#7a1b2e", "#c23a12", "#f59f00"]],
  ["green", "Highland green", ["#0a4a2b", "#14743f", "#f0b400"]],
];

/** Colours the page, and remembers them for the sign-in page of this browser. */
export function showTheme(id: string, remember = false) {
  document.documentElement.dataset.theme = id || "indigo";
  if (remember) try { localStorage.setItem("theme", id); } catch {}
}
export const lastTheme = () => { try { return localStorage.getItem("theme") ?? ""; } catch { return ""; } };
