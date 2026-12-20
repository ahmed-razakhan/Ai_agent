import React from "react";

export default function StatusIndicator({ status = "READY", compact = false }) {
  const value = String(status).toUpperCase();

  let label = "Ready";
  let mode = "ready";

  if (value.includes("NOT RECOGNISED")) {
    label = "Voice not recognised";
    mode = "error";
  } else if (value.includes("LISTENING")) {
    label = "NEXA is listening to you";
    mode = "listening";
  } else if (value.includes("THINKING")) {
    label = "Thinking";
    mode = "thinking";
  } else if (value.includes("SPEAKING")) {
    label = "Speaking";
    mode = "speaking";
  } else if (value.includes("MUTED")) {
    label = "Microphone paused";
    mode = "muted";
  } else if (value.includes("LOADING") || value.includes("STARTING")) {
    label = "Starting NEXA";
    mode = "loading";
  } else if (
    value.includes("ERROR") ||
    value.includes("OFFLINE") ||
    value.includes("MISSING")
  ) {
    label = "Needs attention";
    mode = "error";
  }

  return (
    <div className={`status-indicator ${mode} ${compact ? "compact" : ""}`}>
      <span className="status-dot" />

      <span>{label}</span>
    </div>
  );
}
