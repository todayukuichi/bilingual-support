// Small local SVG icon set. No CDN, icon fonts or remote resources.
const shapes = {
  chat: '<path d="M20.5 11.4c0 5.1-4.2 8.8-9.1 8.8a10 10 0 0 1-3.7-.7l-5 1.3 1.4-4.5a8 8 0 0 1-1.4-4.9c0-4.8 4-8.5 8.9-8.5 5 0 8.9 3.7 8.9 8.5Z"/><path d="M8.5 10h6.7m-6.7 4h4.8"/>',
  chats:
    '<path d="M5 3h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H8l-5 3V6a3 3 0 0 1 2-3Z"/><path d="M21 9v12l-4-3h-6M7 8h7m-7 3h4"/>',
  ticket:
    '<path d="M4 5h16q1.5 0 1.5 1.5V10a2.4 2.4 0 1 0 0 4v3.5q0 1.5-1.5 1.5H4q-1.5 0-1.5-1.5V14a2.4 2.4 0 1 0 0-4V6.5Q2.5 5 4 5Z"/><path d="M15 5v2m0 4v2m0 4v2"/>',
  book: '<path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1Zm0 0v14"/>',
  guide: '<circle cx="12" cy="12" r="9.5"/><path d="m10 8 6 4-6 4Z"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  search: '<circle cx="10.6" cy="10.6" r="7"/><path d="m16 16 5 5"/>',
  filter: '<path d="M3 5h18M6 12h12M9 19h6"/>',
  more: '<g fill="currentColor" stroke="none"><circle cx="4.5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19.5" cy="12" r="1.8"/></g>',
  panel:
    '<rect x="2.5" y="4" width="19" height="16" rx="2.5"/><path d="M14.5 4v16m3-11h1m-1 3h1"/>',
  menu: '<path d="M3 5h18M3 12h18M3 19h18"/>',
  clock: '<circle cx="12" cy="12" r="9.3"/><path d="M12 7v5l3 2"/>',
  package: '<path d="m3 7 9-5 9 5v10l-9 5-9-5Zm0 0 9 5 9-5m-9 5v10M7.5 4.5l9 5"/>',
  truck:
    '<path d="M3 17V5h12v12H8m7-9h4l3 5v4h-2m-5 0h1"/><circle cx="6" cy="17" r="2.5"/><circle cx="18" cy="17" r="2.5"/>',
  layers: '<path d="m2 7 10-5 10 5-10 5L2 7Zm0 5 10 5 10-5M2 17l10 5 10-5"/>',
  shield:
    '<path d="M12 2 3.5 5.5v5c0 5.3 3.2 9.3 8.5 11.5 5.3-2.2 8.5-6.2 8.5-11.5v-5Z"/><path d="m8.5 11.8 2.4 2.3 4.9-5"/>',
  wifi: '<path d="M2 8q10-8 20 0M5 12q7-5.6 14 0m-11 4q4-3.2 8 0m-4 3.2h.01" stroke-width="2.25"/>',
  print:
    '<path d="M6 8V3h12v5M6 17H3a1 1 0 0 1-1-1v-6q0-2 2-2h16q2 0 2 2v6q0 1-1 1h-3m-1-6h1"/><rect x="6" y="14" width="12" height="7" rx="1"/>',
  file: '<path d="M13.5 2.5H6q-2 0-2 2v15q0 2 2 2h12q2 0 2-2V9l-6.5-6.5Zm0 0V9H20M8 13h8m-8 4h5"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2.5"/><path d="M4.5 16Q3 16 3 14.5V5a2 2 0 0 1 2-2h9.5Q16 3 16 5"/>',
  lang: '<path d="M2 5h13M8 2v3m4.5 0C12 9 9 13.5 3 16m2-8q2 4 6 6m1 7 5-12 5 12m-8.4-4h6.8"/>',
  sparkle:
    '<path d="M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9Zm8-2q0 4 4 4-4 0-4 4 0-4-4-4 4 0 4-4Z"/>',
  bolt: '<path d="M14 2 4 14h7l-1 8 10-13h-7Z"/>',
  send: '<path d="m3 10 18-7-6.5 18-3.1-7.7L3 10Zm8.4 3.3L21 3"/>',
  swap: '<path d="M3 7h17l-4-4m5 14H4l4 4"/>',
  rotate: '<path d="M4 11a8 8 0 1 1 2 7M4 5v6h6"/>',
  pencil: '<path d="m4 15 12-12q1.2-1 2.2 0L21 5.8q1 1 0 2.2L9 20l-6 1 1-6ZM14 5l5 5"/>',
  note: '<path d="M20 13V5q0-2-2-2H6Q4 3 4 5v14q0 2 2 2h7l7-8Zm-7 8v-6q0-2 2-2h5M8 8h8m-8 4h3"/>',
  terminal: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m6 9 3 3-3 3m6 0h5"/>',
  x: '<path d="M5 5l14 14M19 5 5 19"/>',
  arrow: '<path d="M3 12h17m-7-7 7 7-7 7"/>',
  open: '<path d="M7 17 18 6M7 6h11v11"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  done: '<circle cx="12" cy="12" r="9.5"/><path d="m7 12 3 3 6-6"/>',
  exit: '<path d="M11 4H5q-2 0-2 2v12q0 2 2 2h6M10 12h11m-5-5 5 5-5 5"/>',
  pin: '<path d="m9 5 10 10M8 6l10-3 3 3-3 10m-9-9-6 4 10 10 4-6m-9 1-6 6"/>',
  archive: '<path d="M4 8h16v11q0 2-2 2H6q-2 0-2-2ZM2 3h20v5H2Zm7 10h6"/>',
  save: '<path d="M12 2v13m-5-5 5 5 5-5M3 16v3q0 2 2 2h14q2 0 2-2v-3"/>',
  info: '<circle cx="12" cy="12" r="9.4"/><path d="M12 11v5m0-9v.2"/>',
  history: '<path d="M3 10a9 9 0 1 1 1 7M3 4v6h6m3-3v5l4 2"/>',
  mark: '<path d="M4 21V4m0 0c5-5 10 4 16 0v10c-6 4-11-5-16 0"/>',
  activity: '<path d="M2 12h5l3-9 4 18 3-9h5"/>',
  house: '<path d="M3 10l9-7 9 7v10H3Z"/>',
  lock: '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M7 10V7a5 5 0 1 1 10 0v3m-5 4v3"/>',
};
export function icon(name, size = 18, cls = '') {
  return `<svg aria-hidden="true" class="icon ${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${shapes[name] || shapes.chat}</svg>`;
}
