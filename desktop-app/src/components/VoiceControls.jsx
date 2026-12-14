import React from "react";

export default function VoiceControls({ muted, onStart, onStop, onMute }) {
  return (
    <div className="voice-controls">
      <button className="voice-control start-control" onClick={onStart}>
        <span className="control-icon">🎙</span>

        <span>Start Voice</span>
      </button>

      <button className="voice-control stop-control" onClick={onStop}>
        <span className="control-icon">■</span>

        <span>STOP</span>
      </button>

      <button className="voice-control mute-control" onClick={onMute}>
        <span className="control-icon">{muted ? "🔇" : "◉"}</span>

        <span>{muted ? "Resume" : "Pause"}</span>
      </button>
    </div>
  );
}
