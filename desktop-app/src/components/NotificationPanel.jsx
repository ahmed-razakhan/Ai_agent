import React from "react";

export default function NotificationPanel({
  onCommand,
  onWebsite,
  onNotifications,
}) {
  const services = [
    {
      name: "WhatsApp",
      symbol: "✆",
      className: "whatsapp",
      status: "Not connected",
      site: "whatsapp",
    },
    {
      name: "Instagram",
      symbol: "◎",
      className: "instagram",
      status: "Not connected",
      site: "instagram",
    },
    {
      name: "Website Orders",
      symbol: "▣",
      className: "orders",
      status: "Integration planned",
    },
    {
      name: "Gmail",
      symbol: "✉",
      className: "gmail",
      status: "Not connected",
      site: "gmail",
    },
  ];

  const quickApps = [
    {
      name: "Chrome",
      icon: "◉",
      command: "open chrome",
    },
    {
      name: "VS Code",
      icon: "⌘",
      command: "open vs code",
    },
    {
      name: "Notepad",
      icon: "▤",
      command: "open notepad",
    },
    {
      name: "Explorer",
      icon: "▣",
      command: "open downloads",
    },
  ];

  return (
    <aside className="right-panel">
      {/* NOTIFICATIONS */}

      <div className="notification-header">
        <div>
          <span className="section-label">STAY IN THE LOOP</span>

          <h2>Notifications</h2>
        </div>

        <button onClick={onNotifications}>View all →</button>
      </div>

      <p className="notification-note">
        Connect your accounts to see live alerts.
      </p>

      <div className="notification-items">
        {services.map((service) => (
          <button
            key={service.name}
            className="notification-item"
            onClick={() =>
              service.site ? onWebsite(service.site) : onNotifications()
            }
          >
            <div className={`notification-icon ${service.className}`}>
              {service.symbol}
            </div>

            <div className="notification-text">
              <strong>{service.name}</strong>

              <small>{service.status}</small>
            </div>

            <span className="notification-arrow">›</span>
          </button>
        ))}
      </div>

      <div className="panel-divider" />

      {/* QUICK ACTIONS */}

      <div className="quick-actions-header">
        <span className="section-label">ONE CLICK AWAY</span>

        <h2>Quick Actions</h2>
      </div>

      <div className="quick-links">
        <button onClick={() => onWebsite("youtube")}>
          <span className="youtube-icon">▶</span>
          YouTube
        </button>

        <button onClick={() => onWebsite("whatsapp")}>
          <span className="whatsapp-icon">✆</span>
          WhatsApp
        </button>

        <button onClick={() => onWebsite("instagram")}>
          <span className="instagram-icon">◎</span>
          Instagram
        </button>
      </div>

      {/* APPS */}

      <div className="quick-actions-header">
        <h2>Open Apps</h2>
      </div>

      <div className="desktop-apps">
        {quickApps.map((app) => (
          <button key={app.name} onClick={() => onCommand(app.command)}>
            <span>{app.icon}</span>

            <small>{app.name}</small>
          </button>
        ))}
      </div>

      <div className="right-panel-footer">
        🔒 Local AI · Secure desktop connection
      </div>
    </aside>
  );
}
