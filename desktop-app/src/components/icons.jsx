import React from "react";

// Simple line icons (24x24, stroke based) used across the NEXA layout.
const PATHS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z",
  chat: "M4 5h16v11H8l-4 4z",
  agents: "M12 2 21 7v10l-9 5-9-5V7zM12 2v20M3 7l9 5 9-5",
  projects: "M3 6h7l2 2h9v11H3z",
  files: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  web: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18",
  automation: "M13 2 4 14h7l-1 8 9-12h-7z",
  shortcuts: "M12 3l2.6 5.6 6.1.7-4.5 4.2 1.2 6L12 16.6 6.6 19.5l1.2-6-4.5-4.2 6.1-.7z",
  integrations: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  settings: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM4 12h2M18 12h2M12 4v2M12 18v2M6.3 6.3l1.4 1.4M16.3 16.3l1.4 1.4M6.3 17.7l1.4-1.4M16.3 7.7l1.4-1.4",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7z",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  pencil: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
  doc: "M6 3h8l4 4v14H6zM14 3v4h4",
  send: "M3 11l18-8-8 18-2-8z",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18",
  arrow: "M5 12h14M13 6l6 6-6 6",
  close: "M6 6l12 12M18 6 6 18",
  minus: "M5 12h14",
  keyboard: "M3 7h18v10H3zM7 11h.01M11 11h.01M15 11h.01M7 14h10",
};

export function Icon({ name, size = 20, className = "" }) {
  const d = PATHS[name] || PATHS.sparkle;
  return (
    <svg
      className={`nx-icon ${className}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  );
}
