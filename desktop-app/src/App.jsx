import React, { useState, useEffect, useRef, useCallback } from "react";

import gsap from "gsap";

import AIOrb from "./components/AIOrb.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import NotificationPanel from "./components/NotificationPanel.jsx";
import StatusIndicator from "./components/StatusIndicator.jsx";
import { Icon } from "./components/icons.jsx";
import UnifiedInbox from "./components/UnifiedInbox.jsx";

const workspaceLinks = [
  { name: "Home", icon: "home" },
  { name: "Chat", icon: "chat" },
  { name: "Agents", icon: "agents" },
  { name: "Projects", icon: "projects" },
  { name: "Files", icon: "files" },
  { name: "Web", icon: "web" },
  { name: "Automation", icon: "automation" },
];

const personalizeLinks = [
  { name: "Shortcuts", icon: "shortcuts" },
  { name: "Integrations", icon: "integrations" },
  { name: "Settings", icon: "settings" },
];

const shortcuts = {
  Agents: [
    ["Google Chrome", "open chrome"],
    ["VS Code", "open vs code"],
    ["Calculator", "open calculator"],
    ["Notepad", "open notepad"],
  ],

  Files: [
    ["Open Downloads", "open downloads"],
    ["Open Desktop", "open desktop"],
    ["Create Test Folder", "create a folder named NEXA Test on Desktop"],
    ["Take Screenshot", "take a screenshot"],
  ],

  Automation: [
    ["Open Chrome", "open chrome"],
    ["Play Kesariya", "play Kesariya"],
    ["Scroll Down", "scroll down"],
    ["Take Screenshot", "take a screenshot"],
  ],
};

const webLinks = [
  ["YouTube", "youtube"],
  ["WhatsApp", "whatsapp"],
  ["Instagram", "instagram"],
  ["Gmail", "gmail"],
  ["GitHub", "github"],
];

function getTime() {
  return new Date().toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function getDate() {
  return new Date().toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function Workspace({ view, onCommand, onWebsite, onBack }) {
  const items = shortcuts[view];

  return (
    <div className="workspace-page">
      <div className="workspace-label">✦ NEXA / {view.toUpperCase()}</div>

      <h1>{view}</h1>

      <p>Manage your digital world using your personal AI assistant.</p>

      {items && (
        <div className="workspace-grid">
          {items.map(([label, command]) => (
            <button
              key={label}
              className="workspace-card"
              onClick={() => onCommand(command)}
            >
              <span className="workspace-card-icon">✦</span>

              <strong>{label}</strong>

              <small>Execute using NEXA</small>
            </button>
          ))}
        </div>
      )}

      {view === "Web" && (
        <div className="workspace-grid">
          {webLinks.map(([label, site]) => (
            <button
              key={site}
              className="workspace-card"
              onClick={() => onWebsite(site)}
            >
              <span className="workspace-card-icon">◎</span>

              <strong>{label}</strong>

              <small>Open website</small>
            </button>
          ))}
        </div>
      )}

      {view === "Notifications" && (
        <div className="workspace-placeholder">
          <span>✦</span>

          <h3>Priority Notifications</h3>

          <p>
            WhatsApp, Instagram, Gmail and website order integrations will
            appear here after connection.
          </p>

          <small>No accounts connected yet.</small>
        </div>
      )}

      {view === "Settings" && (
        <div className="settings-grid">
          <div>
            <span>Keyboard shortcut</span>
            <strong>Windows + Alt + S</strong>
          </div>

          <div>
            <span>Voice engine</span>
            <strong>Python + Whisper</strong>
          </div>

          <div>
            <span>AI engine</span>
            <strong>Ollama</strong>
          </div>

          <div>
            <span>Interface</span>
            <strong>React + CSS + GSAP</strong>
          </div>
        </div>
      )}

      <button className="workspace-back" onClick={onBack}>
        ← Back to Assistant
      </button>
    </div>
  );
}

export default function App() {
  const [page, setPage] = useState("Home");

  const [status, setStatus] = useState("READY");

  const [muted, setMuted] = useState(false);

  const [audioLevel, setAudioLevel] = useState(0);

  const [messages, setMessages] = useState([]);

  const [time, setTime] = useState(getTime());

  const [toast, setToast] = useState("");

  const appRef = useRef(null);
  const toastTimer = useRef(null);
  const messageId = useRef(0);

  // =====================================
  // NOTIFICATIONS
  // =====================================

  const showToast = useCallback((message) => {
    setToast(message);

    if (toastTimer.current) {
      clearTimeout(toastTimer.current);
    }

    toastTimer.current = setTimeout(() => {
      setToast("");
    }, 4500);
  }, []);

  // =====================================
  // CHAT MESSAGES
  // =====================================

  const addMessage = useCallback((role, text) => {
    const message = String(text || "").trim();

    if (!message) return;

    setMessages((previous) => {
      const updated = [...previous];

      const last = updated[updated.length - 1];

      if (
        role === "nexa" &&
        last?.role === "nexa" &&
        Date.now() - last.created < 10000
      ) {
        updated[updated.length - 1] = {
          ...last,
          text: `${last.text} ${message}`,
          created: Date.now(),
        };
      } else {
        updated.push({
          id: ++messageId.current,
          role,
          text: message,
          time: getTime(),
          created: Date.now(),
        });
      }

      return updated.slice(-100);
    });
  }, []);

  // =====================================
  // INITIALIZE
  // =====================================

  useEffect(() => {
    const clockInterval = setInterval(() => {
      setTime(getTime());
    }, 15000);

    const animation = gsap.context(() => {
      gsap.fromTo(
        ".nexa-window",
        {
          opacity: 0,
          scale: 0.96,
          y: 15,
        },
        {
          opacity: 1,
          scale: 1,
          y: 0,
          duration: 0.9,
          ease: "power3.out",
        },
      );

      gsap.fromTo(
        ".sidebar",
        {
          x: -35,
          opacity: 0,
        },
        {
          x: 0,
          opacity: 1,
          duration: 0.9,
          delay: 0.2,
          ease: "power3.out",
        },
      );

      gsap.fromTo(
        ".right-panel",
        {
          x: 25,
          opacity: 0,
        },
        {
          x: 0,
          opacity: 1,
          duration: 0.9,
          delay: 0.3,
          ease: "power3.out",
        },
      );
    }, appRef);

    if (!window.nexa) {
      showToast("Browser preview only. Run Electron for real AI controls.");

      return () => {
        clearInterval(clockInterval);
        animation.revert();
      };
    }

    const unsubscribe = window.nexa.onEvent((event) => {
      if (!event) return;

      if (event.type === "state") {
        setStatus(String(event.data || "READY").toUpperCase());
      }

      if (event.type === "level") {
        setAudioLevel(Math.max(0, Math.min(1, Number(event.data) || 0)));
      }

      if (event.type === "user") {
        addMessage("user", event.data);
      }

      if (event.type === "nexa") {
        addMessage("nexa", event.data);
      }

      if (event.type === "muted") {
        setMuted(Boolean(event.data));
      }

      if (event.type === "error") {
        showToast(String(event.data || "NEXA error").slice(0, 180));
      }
    });

    const startTimer = setTimeout(() => {
      window.nexa.start().then((result) => {
        if (!result?.ok) {
          showToast(result?.error || "Voice engine failed");
        }
      });
    }, 700);

    return () => {
      clearInterval(clockInterval);
      clearTimeout(startTimer);

      unsubscribe();

      animation.revert();
    };
  }, [addMessage, showToast]);

  // =====================================
  // VOICE ACTIONS
  // =====================================

  const startVoice = async () => {
    if (!window.nexa) {
      showToast("Electron is not connected.");
      return;
    }

    const result = await window.nexa.start();

    if (!result.ok) {
      showToast(result.error);
    }
  };

  const stopVoice = async () => {
    if (!window.nexa) return;

    await window.nexa.stop();

    setStatus("READY");
    setMuted(false);
    setAudioLevel(0);

    showToast("NEXA stopped. Click Start Voice to restart.");
  };

  const toggleMute = async () => {
    if (!window.nexa) return;

    const result = await window.nexa.mute(!muted);

    if (!result.ok) {
      showToast(result.error);
      return;
    }

    setMuted(!muted);
  };

  const sendMessage = async (message) => {
    const text = String(message || "").trim();

    if (!text) return;

    if (!window.nexa) {
      showToast("Open NEXA inside Electron.");
      return;
    }

    const result = await window.nexa.send(text);

    if (!result.ok) {
      showToast(result.error);
    }
  };

  const openWebsite = async (site) => {
    if (!window.nexa) return;

    const result = await window.nexa.openSite(site);

    if (!result.ok) {
      showToast(result.error);
    }
  };

  const windowAction = async (action) => {
    if (!window.nexa) return;

    await window.nexa.window(action);
  };

  // =====================================
  // UI
  // =====================================

  return (
    <div className="nexa-root" ref={appRef}>
      <div className="nexa-window">
        {/* HEADER */}

        <header className="nexa-header">
          <div className="header-brand">
            <div className="brand-logo">
              <Icon name="sparkle" size={22} />
            </div>

            <div>
              <strong>NEXA AI</strong>
              <small>YOUR PERSONAL AI AGENT</small>
            </div>
          </div>

          <nav className="header-navigation">
            {["Home", "Chat", "Agents", "Files", "Web"].map((item) => (
              <button
                key={item}
                className={page === item ? "active" : ""}
                onClick={() => setPage(item)}
              >
                {item}
              </button>
            ))}
          </nav>

          <div className="header-right">
            <button
              className="icon-btn"
              title="Search chat"
              onClick={() => document.querySelector(".chat-input input")?.focus()}
            >
              <Icon name="search" />
            </button>

            <button
              className="icon-btn has-dot"
              title="Notifications"
              onClick={() => setPage("Notifications")}
            >
              <Icon name="bell" />
            </button>

            <div className="avatar" title={`${time} · ${getDate()}`}>
              A
            </div>

            <button
              className="window-btn"
              onClick={() => windowAction("minimize")}
              title="Minimize"
            >
              <Icon name="minus" size={16} />
            </button>

            <button
              className="window-btn"
              onClick={() => windowAction("hide")}
              title="Hide NEXA"
            >
              <Icon name="close" size={16} />
            </button>
          </div>
        </header>

        {/* MAIN CONTENT */}

        <div className={`nexa-layout ${page === "Chat" ? "chat-page" : ""}`}>
          {/* LEFT SIDEBAR */}

          <aside className="sidebar">
            <span className="sidebar-label">WORKSPACE</span>

            <div className="sidebar-links">
              {workspaceLinks.map((item) => (
                <button
                  key={item.name}
                  className={page === item.name ? "selected" : ""}
                  onClick={() => setPage(item.name)}
                >
                  <span className="sidebar-icon">
                    <Icon name={item.icon} />
                  </span>

                  <span className="sidebar-text">{item.name}</span>
                </button>
              ))}
            </div>

            <span className="sidebar-label">PERSONALIZE</span>

            <div className="sidebar-links">
              {personalizeLinks.map((item) => (
                <button
                  key={item.name}
                  className={page === item.name ? "selected" : ""}
                  onClick={() => setPage(item.name)}
                >
                  <span className="sidebar-icon">
                    <Icon name={item.icon} />
                  </span>

                  <span className="sidebar-text">{item.name}</span>
                </button>
              ))}
            </div>

            <div className="sidebar-footer">
              <div className="sidebar-mini-orb">
                <Icon name="sparkle" size={20} />
              </div>

              <strong>
                Your personal
                <br />
                AI assistant.
              </strong>

              <p>
                Talk naturally.
                <br />
                Get things done.
              </p>

              <span>
                <Icon name="keyboard" size={14} /> Win + Alt + S
              </span>
            </div>
          </aside>

          {/* CENTER */}

          <main className="center-panel">
            {page === "Home" ? (
              <div className="hero">
                <div className="hero-title">
                  <span className="hero-kicker">
                    <Icon name="sparkle" size={14} /> PERSONAL AI ASSISTANT
                  </span>
                  <span className="hero-version">NEXA v2.0</span>
                  <h1>
                    Intelligence,
                    <br />
                    <em>Reimagined.</em>
                  </h1>
                  <p>Talk, create, automate, and get things done — with NEXA.</p>
                </div>

                <AIOrb
                  status={status}
                  level={audioLevel}
                  muted={muted}
                  onStart={startVoice}
                  onStop={stopVoice}
                  onMute={toggleMute}
                />

                <div className="hero-actions">
                  <button onClick={() => setPage("Chat")}>
                    <Icon name="chat" />
                    <strong>Chat</strong>
                    <small>Ask anything</small>
                  </button>
                  <button
                    onClick={() =>
                      showToast('Say: "make a folder named My Site" to create a project.')
                    }
                  >
                    <Icon name="pencil" />
                    <strong>Create</strong>
                    <small>Make a project</small>
                  </button>
                  <button onClick={() => setPage("Automation")}>
                    <Icon name="bolt" />
                    <strong>Automate</strong>
                    <small>Build workflows</small>
                  </button>
                  <button onClick={() => setPage("Files")}>
                    <Icon name="chart" />
                    <strong>Analyze</strong>
                    <small>Get insights</small>
                  </button>
                </div>

                <button className="talk-bar" onClick={startVoice}>
                  <span className="talk-mic">
                    <Icon name="mic" />
                  </span>
                  <span>Tap to talk with NEXA</span>
                </button>
              </div>
            ) : page === "Chat" ? (
              <UnifiedInbox
                messages={messages}
                status={muted ? "MUTED" : status}
                onSend={sendMessage}
                onWebsite={openWebsite}
              />
            ) : (
              <Workspace
                view={page}
                onCommand={sendMessage}
                onWebsite={openWebsite}
                onBack={() => setPage("Home")}
              />
            )}
          </main>

          {/* CHAT */}

          {page !== "Chat" && (
            <ChatPanel
              messages={messages}
              status={muted ? "MUTED" : status}
              onSend={sendMessage}
            />
          )}

          {/* RIGHT */}

          {page !== "Chat" && (
            <NotificationPanel
              onCommand={sendMessage}
              onWebsite={openWebsite}
              onNotifications={() => setPage("Notifications")}
            />
          )}
        </div>

        {/* FOOTER */}

        <footer className="nexa-footer">
          <div>
            <span className="footer-dot" />

            <StatusIndicator status={muted ? "MUTED" : status} compact />
          </div>

          <span>✦ POWERED BY NEXA LOCAL AI</span>

          <span>NEXA 1.0 · WINDOWS</span>
        </footer>
      </div>

      {/* TOAST */}

      {toast && (
        <div className="nexa-toast">
          <span>✦</span>

          <p>{toast}</p>

          <button onClick={() => setToast("")}>×</button>
        </div>
      )}
    </div>
  );
}
