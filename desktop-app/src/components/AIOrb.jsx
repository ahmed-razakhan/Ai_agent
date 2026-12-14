import React, { useEffect, useRef } from "react";

import gsap from "gsap";

import VoiceControls from "./VoiceControls.jsx";
import StatusIndicator from "./StatusIndicator.jsx";

export default function AIOrb({
  status,
  level = 0,
  muted,
  onStart,
  onStop,
  onMute,
}) {
  const containerRef = useRef(null);

  const outerRing = useRef(null);
  const middleRing = useRef(null);
  const innerRing = useRef(null);
  const coreRef = useRef(null);

  const active = /LISTENING|THINKING|SPEAKING/i.test(status);

  useEffect(() => {
    const context = gsap.context(() => {
      gsap.to(outerRing.current, {
        rotation: 360,
        duration: 35,
        repeat: -1,
        ease: "none",
        transformOrigin: "50% 50%",
      });

      gsap.to(middleRing.current, {
        rotation: -360,
        duration: 24,
        repeat: -1,
        ease: "none",
        transformOrigin: "50% 50%",
      });

      gsap.to(innerRing.current, {
        rotation: 360,
        duration: 15,
        repeat: -1,
        ease: "none",
        transformOrigin: "50% 50%",
      });

      gsap.to(coreRef.current, {
        y: -7,
        duration: 2.7,
        repeat: -1,
        yoyo: true,
        ease: "sine.inOut",
      });

      gsap.fromTo(
        ".orb-svg",
        {
          scale: 0.75,
          opacity: 0,
        },
        {
          scale: 1,
          opacity: 1,
          duration: 1.3,
          ease: "power3.out",
        },
      );
    }, containerRef);

    return () => context.revert();
  }, []);

  const reaction = active ? 1 + Math.max(0, level) * 0.12 : 1;

  return (
    <div className="orb-container" ref={containerRef}>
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

        <svg
          className="orb-svg"
          viewBox="0 0 440 440"
          aria-label="Animated NEXA orb"
          style={{
            transform: `scale(${reaction})`,
          }}
        >
          <defs>
            <linearGradient id="nexaGradient" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#00d9ff" />

              <stop offset="25%" stopColor="#5b63ff" />

              <stop offset="55%" stopColor="#d656ff" />

              <stop offset="80%" stopColor="#ff69d1" />

              <stop offset="100%" stopColor="#00d9ff" />
            </linearGradient>

            <linearGradient id="nexaGradientTwo" x1="1" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#fb5bda" />

              <stop offset="50%" stopColor="#8958ff" />

              <stop offset="100%" stopColor="#20ceff" />
            </linearGradient>

            <radialGradient id="nexaCore">
              <stop offset="0%" stopColor="#302074" />

              <stop offset="60%" stopColor="#180c42" />

              <stop offset="100%" stopColor="#090a21" />
            </radialGradient>

            <filter id="orbGlow" x="-50%" y="-50%" width="200%" height="200%">
              <feGaussianBlur stdDeviation="12" />
            </filter>

            <filter
              id="orbSharpGlow"
              x="-50%"
              y="-50%"
              width="200%"
              height="200%"
            >
              <feGaussianBlur stdDeviation="3" result="blur" />

              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          {/* CENTER CORE */}

          <g ref={coreRef}>
            <circle cx="220" cy="220" r="142" fill="url(#nexaCore)" />

            <circle
              cx="220"
              cy="220"
              r="151"
              fill="none"
              stroke="url(#nexaGradient)"
              strokeWidth="14"
              opacity="0.75"
              filter="url(#orbGlow)"
            />
          </g>

          {/* OUTER ROTATING RINGS */}

          <g ref={outerRing} fill="none">
            <circle
              cx="220"
              cy="220"
              r="154"
              stroke="url(#nexaGradient)"
              strokeWidth="9"
              strokeDasharray="210 30 90 35 370"
              strokeLinecap="round"
              filter="url(#orbSharpGlow)"
            />

            <circle
              cx="220"
              cy="220"
              r="173"
              stroke="#8c63ff"
              strokeWidth="2"
              opacity="0.5"
              strokeDasharray="40 30 100 40"
            />
          </g>

          {/* MIDDLE RINGS */}

          <g ref={middleRing} fill="none">
            <ellipse
              cx="220"
              cy="220"
              rx="147"
              ry="116"
              transform="rotate(40 220 220)"
              stroke="url(#nexaGradientTwo)"
              strokeWidth="5"
              strokeDasharray="200 30 300 25"
              filter="url(#orbSharpGlow)"
            />

            <ellipse
              cx="220"
              cy="220"
              rx="126"
              ry="153"
              transform="rotate(-45 220 220)"
              stroke="url(#nexaGradient)"
              strokeWidth="4"
              strokeDasharray="90 20 310 40"
            />
          </g>

          {/* INNER RINGS */}

          <g ref={innerRing} fill="none">
            <circle
              cx="220"
              cy="220"
              r="123"
              stroke="url(#nexaGradient)"
              strokeWidth="2"
              strokeDasharray="110 30 80 40"
            />

            <circle
              cx="220"
              cy="220"
              r="109"
              stroke="#a96bff"
              strokeWidth="1.5"
              opacity="0.6"
              strokeDasharray="5 10 60 30"
            />
          </g>

          {/* NEXA TEXT */}

          <g className="orb-text">
            <text
              x="220"
              y="229"
              textAnchor="middle"
              fill="#ffffff"
              fontSize="52"
              fontWeight="700"
              letterSpacing="11"
              fontFamily="Segoe UI, Arial"
            >
              NEXA
            </text>

            <text
              x="220"
              y="257"
              textAnchor="middle"
              fill="#a99fd8"
              fontSize="10"
              letterSpacing="4"
            >
              YOUR AI AGENT
            </text>
          </g>
        </svg>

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
