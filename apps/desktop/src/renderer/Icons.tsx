const lines = {
  panel: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M9 4v16",
  plus: "M5 12h14m-7-7v14",
  close: "M6 6l12 12M18 6 6 18",
  history: "M3 5v5h5M3.5 10a9 9 0 1 1 1.7 7M12 7v5l3 2",
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM16 16l5 5",
  tune: "M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z",
  erase: "m4 12 9-9 8 8-9 9H9l-5-5q-1.5-1.5 0-3ZM7 9l8 8m-3 3h9",
  chip: "M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2ZM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  desktop: "M5 4h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM12 17v3m-4 0h8",
  globe: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3q-8 9 0 18 8-9 0-18Z",
  down: "m6 9 6 6 6-6",
  attach: "m20 11-8 8a6 6 0 0 1-8.5-8.5L12 2a4 4 0 0 1 5.7 5.7L9 16.4a2 2 0 0 1-2.8-2.8l8-8",
  mic: "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 11v1a7 7 0 0 0 14 0v-1M12 19v3",
  send: "M12 20V4m-7 7 7-7 7 7",
  folder: "M3 6q0-2 2-2h5l2 3h7q2 0 2 2v9q0 2-2 2H5q-2 0-2-2ZM3 10h18",
  cube: "m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5m-9 5v10",
  image: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 17l5-5 4 4 4-5 5 5M10 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z",
  copy: "M9 9h11v12H9zM15 6V3H4v12h2",
  check: "m4 12 5 5L20 6",
  pause: "M8 5v14m8-14v14",
  stop: "M6 6h12v12H6z",
  play: "M7 4l13 8-13 8Z",
  right: "m9 6 6 6-6 6",
};

export function Icon({ name, size = 17 }: { name: keyof typeof lines; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={lines[name]} />
  </svg>;
}

/** Folded wing, with the beak and eye cut out of the silhouette. */
export function RavenMark() {
  return <svg className="raven-mark" aria-hidden="true" viewBox="0 0 72 64" fill="currentColor">
    <path fillRule="evenodd" d="M2 11 38 22 45 11 56 11 69 22 55 21 44 40 17 58 26 37ZM48 15l6 1-5 2z"/>
    <path opacity=".64" d="M8 3 41 11 36 19Z"/>
    <path opacity=".58" d="m9 23 14 15-5 6Z"/>
    <path opacity=".38" d="m2 11 36 11-12 15Z" fill="#fff3cd"/>
    <path opacity=".32" d="m26 37 18 3-27 18Z" fill="#9d4110"/>
  </svg>;
}

const heights = [9, 20, 34, 16, 42, 54, 22, 35, 16, 9, 22, 12, 7, 4, 3, 3, 3];
export function Signal({ listening }: { listening: boolean }) {
  const wave = <svg viewBox="0 0 122 60" aria-hidden="true" className="wave">
    {heights.map((h, i) => <rect key={i} x={i * 7 + 3} y={30-h/2} width="3" height={h}
      rx="1.5" opacity={1 - i/18} />)}
  </svg>;
  return <div className={listening ? "signal listening" : "signal"} aria-hidden="true">
    {wave}<RavenMark />{wave}
  </div>;
}
