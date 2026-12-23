import React, { useEffect, useRef } from "react";

import VoiceControls from "./VoiceControls.jsx";
import StatusIndicator from "./StatusIndicator.jsx";
import { createOrbScene } from "./orbScene.js";

export default function AIOrb({
  status,
  level = 0,
  muted,
  onStart,
  onStop,
  onMute,
}) {
  const orbHost = useRef(null);
  const orbScene = useRef(null);

  const active = /LISTENING|THINKING|SPEAKING/i.test(status);

  // The three.js scene is created once and removed when this screen closes.
  useEffect(() => {
    orbScene.current = createOrbScene(orbHost.current);

    return () => {
      orbScene.current?.destroy();
      orbScene.current = null;
    };
  }, []);

  useEffect(() => {
    orbScene.current?.setActive(active);
  }, [active]);

  useEffect(() => {
    orbScene.current?.setLevel(level);
  }, [level]);

  return (
    <div className="orb-container">
      <div className="orb-header">
        <span>✦ PERSONAL AI ASSISTANT</span>

        <span>NEXA / 1.0</span>
      </div>

      <div className="orb-introduction">
        <h1>
          Intelligence,
          <br />
          <em>reimagined.</em>
        </h1>

        <p>Just speak. NEXA takes care of the rest.</p>
      </div>

      {/* ORB */}

      <div className="orb-visual">
        <div className="orb-background-glow" />

        <div className="orb-canvas-host" ref={orbHost} aria-label="Animated NEXA orb" />

        <div className="orb-label">
          <strong>NEXA</strong>

          <small>YOUR AI AGENT</small>
        </div>

        {/* VOICE WAVEFORM */}

        <div className="voice-waveform">
          {Array.from({ length: 35 }, (_, index) => (
            <span
              key={index}
              style={{
                height: `${
                  7 + Math.abs(Math.sin(index * 0.7)) * (12 + level * 35)
                }px`,
              }}
            />
          ))}
        </div>
      </div>

      <div className="orb-current-status">
        <StatusIndicator status={muted ? "MUTED" : status} />
      </div>

      {/* CONTROLS */}

      <VoiceControls
        muted={muted}
        onStart={onStart}
        onStop={onStop}
        onMute={onMute}
      />

      <div className="orb-bottom-hint">
        PRESS WINDOWS + ALT + S TO SHOW OR HIDE
      </div>
    </div>
  );
}
