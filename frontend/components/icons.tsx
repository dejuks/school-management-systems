/** Line icons drawn on a 20 x 20 grid. */
const PATHS: Record<string, string> = {
  home: "M3 9l7-6 7 6v8H3zM8 17v-5h4v5", desk: "M3 17V7h14v10M3 11h14M7 7V3h6v4", people: "M7 9a3 3 0 100-6 3 3 0 000 6zM1 17c0-4 3-6 6-6s6 2 6 6M13 4a3 3 0 010 5M15 11c3 1 4 3 4 6",
  check: "M4 3h12v14H4zM7 10l2 2 4-5", book: "M10 5c-2-2-5-2-8-2v12c3 0 6 0 8 2 2-2 5-2 8-2V3c-3 0-6 0-8 2zM10 5v12", pen: "M4 17l1-4L14 4l3 3-9 9zM12 6l3 3", money: "M2 5h16v10H2zM10 12a2 2 0 100-4 2 2 0 000 4M5 10h0M15 10h0",
  chart: "M3 17V9M8 17V4M13 17v-6M18 17V7", shelf: "M3 3h4v14H3zM8 3h4v14H8zM13 4l3-1 3 13-3 1z", horn: "M3 8v4h3l7 4V4L6 8zM16 7c1 2 1 4 0 6",
  gear: "M10 13a3 3 0 100-6 3 3 0 000 6zM10 2v3M10 15v3M2 10h3M15 10h3M4 4l2 2M14 14l2 2M16 4l-2 2M6 14l-2 2", screen: "M2 4h16v10H2zM7 17h6M10 14v3", list: "M4 5h1M4 10h1M4 15h1M8 5h9M8 10h9M8 15h9",
  badge: "M4 2h12v16H4zM10 9a2 2 0 100-4 2 2 0 000 4zM7 14c0-2 1-3 3-3s3 1 3 3", box: "M3 6l7-3 7 3v8l-7 3-7-3zM3 6l7 3 7-3M10 9v8", bus: "M3 4h14v10H3zM3 9h14M6 17v-3M14 17v-3M6 12h0M14 12h0", bed: "M2 16V5M2 13h16v3M18 13v-3H7V8H2",
  medal: "M10 12a4 4 0 100-8 4 4 0 000 8zM7 11l-2 7 5-2 5 2-2-7", globe: "M10 18a8 8 0 100-16 8 8 0 000 16zM2 10h16M10 2c3 3 3 13 0 16M10 2c-3 3-3 13 0 16", star: "M10 3l2 5h5l-4 3 2 6-5-4-5 4 2-6-4-3h5z",
  video: "M2 5h11v10H2zM13 9l5-3v8l-5-3z", flag: "M4 18V3h11l-3 4 3 4H4", cap: "M1 8l9-4 9 4-9 4zM5 10v4c3 2 7 2 10 0v-4", file: "M5 2h7l4 4v12H5zM12 2v4h4M8 10h5M8 14h5",
  menu: "M3 5h14M3 10h14M3 15h14", search: "M9 15a6 6 0 100-12 6 6 0 000 12zM14 14l4 4", calendar: "M3 4h14v13H3zM3 8h14M7 2v4M13 2v4", task: "M3 3h14v14H3zM6 10l3 3 5-6", chat: "M3 4h14v9H9l-4 4v-4H3z", bell: "M5 14V9a5 5 0 0110 0v5l2 1H3zM8 17h4",
  down: "M5 8l5 5 5-5", right: "M8 5l5 5-5 5", edit: "M4 16l1-4 8-8 3 3-8 8z", close: "M5 5l10 10M15 5L5 15", grid: "M3 3h5v5H3zM12 3h5v5h-5zM3 12h5v5H3zM12 12h5v5h-5z", leave: "M8 3H3v14h5M12 6l4 4-4 4M16 10H7",
};
export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name] ?? PATHS.file} /></svg>;
}
