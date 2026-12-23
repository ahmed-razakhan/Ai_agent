import React, { useEffect, useState, useCallback } from "react";

import ChatPanel from "./ChatPanel.jsx";
import { Icon } from "./icons.jsx";

const BACKEND = "http://127.0.0.1:3002";

// Only sources that really exist. Instagram has no reader yet.
const SOURCES = [
  { key: "all", label: "All Messages" },
  { key: "whatsapp", label: "WhatsApp" },
  { key: "instagram", label: "Instagram" },
  { key: "gmail", label: "Gmail" },
];

function Brand({ name }) {
  if (name === "whatsapp") return <span className="inbox-brand wa">WA</span>;
  if (name === "instagram") return <span className="inbox-brand ig">IG</span>;
  return <span className="inbox-brand gm">M</span>;
}

function formatTime(seconds) {
  if (!seconds) return "";
  const date = new Date(seconds * 1000);
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString([], { day: "numeric", month: "short" });
}

function initial(text) {
  const clean = (text || "").trim();
  if (!clean || /^\+?\d/.test(clean)) return "#";
  return clean.charAt(0).toUpperCase();
}

// A steady colour per name, like WhatsApp's coloured avatars.
function avatarColor(text) {
  let hash = 0;
  for (const ch of String(text || "")) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return `hsl(${hash % 360} 42% 38%)`;
}

async function api(path, options = {}) {
  try {
    const response = await fetch(`${BACKEND}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json" },
    });
    return await response.json();
  } catch {
    return { ok: false, error: "NEXA backend is not running." };
  }
}

// A NEXA draft reply. It is never sent until you press Send and confirm.
function DraftCard({ draft, onChanged }) {
  const [text, setText] = useState(draft.text);
  const [note, setNote] = useState(draft.error || "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setText(draft.text);
    setNote(draft.error || "");
  }, [draft.id, draft.text, draft.error]);

  const sending = draft.status === "sending" || busy;

  async function save() {
    const result = await api(`/api/drafts/${draft.id}`, {
      method: "PATCH",
      body: JSON.stringify({ text }),
    });
    if (!result.ok) setNote(result.error || "Could not save the edit.");
    onChanged();
    return result.ok;
  }

  async function send() {
    if (!text.trim()) {
      setNote("The reply is empty.");
      return;
    }
    const where = draft.source === "whatsapp" ? "WhatsApp" : "email";
    const confirmed = window.confirm(`Send this reply by ${where} to ${draft.title}?\n\n${text}`);
    if (!confirmed) return;

    setBusy(true);
    setNote("");
    if (text !== draft.text && !(await save())) {
      setBusy(false);
      return;
    }
    const result = await api(`/api/drafts/${draft.id}/send`, {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    });
    setBusy(false);
    setNote(result.ok ? "Sent." : result.error || "Could not send.");
    onChanged();
  }

  async function discard() {
    setBusy(true);
    await api(`/api/drafts/${draft.id}`, { method: "DELETE" });
    setBusy(false);
    onChanged();
  }

  return (
    <div className="draft-card">
      <div className="draft-head">
        <strong>NEXA draft</strong>
        <span>Not sent. Only Send sends it.</span>
      </div>
      <textarea
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={4}
        maxLength={1000}
        disabled={sending}
      />
      {note && <p className="draft-note">{note}</p>}
      <div className="draft-actions">
        <button onClick={discard} disabled={sending}>
          Discard
        </button>
        <button onClick={save} disabled={sending || text === draft.text}>
          Save edit
        </button>
        <button className="send" onClick={send} disabled={sending}>
          {draft.status === "sending"
            ? "Sending…"
            : draft.source === "whatsapp"
              ? "Send on WhatsApp"
              : "Send email"}
        </button>
      </div>
    </div>
  );
}

export default function UnifiedInbox({ messages, status, onSend, onWebsite }) {
  const [filter, setFilter] = useState("all");
  const [gmail, setGmail] = useState({ loading: true, ok: false, emails: [], error: "" });
  const [wa, setWa] = useState({ loading: true, ok: false, chats: [], error: "" });
  const [selected, setSelected] = useState({ kind: "nexa" });
  const [query, setQuery] = useState("");
  const [backendNote, setBackendNote] = useState("");
  const [drafts, setDrafts] = useState([]);
  const [draftNote, setDraftNote] = useState("");

  // A draft note belongs to the chat it was written for, so clear it on every selection.
  useEffect(() => {
    setDraftNote("");
  }, [selected]);

  const loadGmail = useCallback(async () => {
    setGmail((prev) => ({ ...prev, loading: true }));
    try {
      const response = await fetch(`${BACKEND}/api/inbox/gmail`);
      if (response.status === 404) {
        // The backend is running but is an older version without this route.
        setGmail({
          loading: false,
          ok: false,
          emails: [],
          error: "The NEXA backend is out of date. Restart it to load Gmail.",
        });
        return;
      }
      const data = await response.json();
      if (data.ok) {
        setGmail({ loading: false, ok: true, emails: data.emails || [], error: "" });
      } else {
        setGmail({ loading: false, ok: false, emails: [], error: data.error || "Gmail is not connected." });
      }
    } catch {
      setGmail({
        loading: false,
        ok: false,
        emails: [],
        error: "NEXA backend is not running. Start it, then press Refresh Inbox.",
      });
    }
  }, []);

  const loadWhatsapp = useCallback(async () => {
    try {
      const response = await fetch(`${BACKEND}/api/inbox/whatsapp`);
      if (response.status === 404) {
        setWa({
          loading: false,
          ok: false,
          chats: [],
          error: "The NEXA backend is out of date. Restart it to load WhatsApp.",
        });
        return;
      }
      const data = await response.json();
      setWa(
        data.ok
          ? { loading: false, ok: true, chats: data.chats || [], error: "" }
          : { loading: false, ok: false, chats: [], error: data.error || "WhatsApp is not connected." },
      );
    } catch {
      setWa({
        loading: false,
        ok: false,
        chats: [],
        error: "NEXA backend is not running. Start it, then press Refresh Inbox.",
      });
    }
  }, []);

  const refreshDrafts = useCallback(async () => {
    const result = await api("/api/drafts");
    if (result.ok) setDrafts(result.drafts || []);
  }, []);

  const refreshAll = useCallback(() => {
    loadGmail();
    loadWhatsapp();
    refreshDrafts();
  }, [loadGmail, loadWhatsapp, refreshDrafts]);

  // After a WhatsApp send, the bridge saves the sent message about a second later,
  // so load the chats again straight away and once more after that.
  const refreshWhatsapp = useCallback(() => {
    refreshDrafts();
    loadWhatsapp();
    setTimeout(loadWhatsapp, 1500);
  }, [loadWhatsapp, refreshDrafts]);

  // The open draft for a WhatsApp chat (by chat id) or a Gmail message (by message id).
  const openDraft = (source, id) => {
    if (!id) return undefined;
    return drafts.find(
      (d) =>
        d.source === source &&
        (source === "whatsapp" ? d.target.jid === id : d.target.messageId === id) &&
        (d.status === "draft" || d.status === "sending"),
    );
  };

  async function writeDraft(source, payload) {
    setDraftNote("NEXA is writing a draft…");
    const result = await api(source === "whatsapp" ? "/api/drafts/whatsapp" : "/api/drafts/gmail", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setDraftNote(result.ok ? "" : result.error || "Could not write a draft.");
    refreshDrafts();
  }

  async function restartBackend() {
    if (!window.nexa?.restartBackend) {
      setBackendNote("Restart works only inside the NEXA app.");
      return;
    }
    setBackendNote("Restarting the NEXA backend…");
    const result = await window.nexa.restartBackend();
    setBackendNote(result.ok ? "Backend restarted." : result.error);
    refreshAll();
  }

  useEffect(() => {
    refreshAll();
    const timer = setInterval(refreshAll, 60000);
    // New WhatsApp messages arrive all day, so check the bridge's saved chats every 5 seconds.
    const whatsappTimer = setInterval(loadWhatsapp, 5000);
    return () => {
      clearInterval(timer);
      clearInterval(whatsappTimer);
    };
  }, [refreshAll, loadWhatsapp]);

  const lastNexa = [...messages].reverse().find((m) => m.role === "nexa");
  const nexaItem = {
    kind: "nexa",
    title: "NEXA Assistant",
    preview: lastNexa ? lastNexa.text : "No conversation yet",
    time: messages.length ? messages[messages.length - 1].time : "",
  };

  const emailItems = gmail.emails.map((mail, index) => ({
    kind: "email",
    id: index,
    title: mail.from.split("<")[0].trim().replace(/"/g, "") || mail.from,
    preview: mail.subject,
    snippet: mail.snippet,
    date: mail.date,
    raw: mail,
  }));

  const waItems = wa.chats.map((chat) => {
    const last = chat.messages[chat.messages.length - 1];
    const prefix = last.fromMe ? "You: " : chat.isGroup && last.sender ? `${last.sender}: ` : "";
    return {
      kind: "wa",
      id: chat.id,
      title: chat.name,
      preview: `${prefix}${last.text}`,
      time: formatTime(last.timestamp),
      chat,
    };
  });

  const showNexa = filter === "all";
  const showEmails = filter === "all" || filter === "gmail";
  const showWa = filter === "all" || filter === "whatsapp";

  const needle = query.trim().toLowerCase();
  const matches = (item) =>
    !needle || `${item.title} ${item.preview}`.toLowerCase().includes(needle);

  const visibleEmails = showEmails ? emailItems.filter(matches) : [];
  const visibleWa = showWa && wa.ok ? waItems.filter(matches) : [];
  const visibleNexa = showNexa && matches(nexaItem) ? nexaItem : null;

  const counts = {
    all: 1 + emailItems.length + (wa.ok ? waItems.length : 0),
    gmail: emailItems.length,
    whatsapp: waItems.length,
  };

  function renderDetail() {
    if (selected.kind === "email") {
      const item = emailItems.find((e) => e.id === selected.id);
      if (!item) return null;
      return (
        <div className="email-detail">
          <div className="email-head">
            <Brand name="gmail" />
            <div>
              <strong>{item.title}</strong>
              <small>{item.raw.from}</small>
            </div>
          </div>
          <h3>{item.preview}</h3>
          <p className="email-date">{item.date}</p>
          <p className="email-snippet">{item.snippet}</p>
          {openDraft("gmail", item.raw.message_id) ? (
            <DraftCard
              key={openDraft("gmail", item.raw.message_id).id}
              draft={openDraft("gmail", item.raw.message_id)}
              onChanged={refreshDrafts}
            />
          ) : (
            <div className="draft-empty">
              <button onClick={() => writeDraft("gmail", { email: item.raw })}>Write a NEXA draft</button>
            </div>
          )}
          {draftNote && <p className="draft-note draft-empty">{draftNote}</p>}
          <p className="email-note">Replies go out only when you press Send.</p>
          <button className="email-open" onClick={() => onWebsite("gmail")}>
            Open in Gmail
          </button>
        </div>
      );
    }
    if (selected.kind === "wa") {
      const item = waItems.find((w) => w.id === selected.id);
      if (!item) return null;
      return (
        <div className="wa-thread">
          <div className="wa-thread-head">
            <span className="wa-avatar" style={{ background: avatarColor(item.title) }}>
              {initial(item.title)}
            </span>
            <div className="wa-thread-title">
              <strong>{item.title}</strong>
              <small>{item.chat.isGroup ? "Group" : `+${item.chat.id.split("@")[0]}`}</small>
            </div>
          </div>
          <div className="wa-thread-body">
            {item.chat.messages.map((m) => (
              <div key={m.id} className={`wa-bubble ${m.fromMe ? "me" : ""}`}>
                {!m.fromMe && item.chat.isGroup && m.sender && <span className="wa-sender">{m.sender}</span>}
                <p>{m.text}</p>
                <time>{formatTime(m.timestamp)}</time>
              </div>
            ))}
          </div>
          {openDraft("whatsapp", item.id) ? (
            <DraftCard
              key={openDraft("whatsapp", item.id).id}
              draft={openDraft("whatsapp", item.id)}
              onChanged={refreshWhatsapp}
            />
          ) : item.chat.messages.some((m) => !m.fromMe) ? (
            <div className="draft-empty">
              <button onClick={() => writeDraft("whatsapp", { chatId: item.id })}>Write a NEXA draft</button>
            </div>
          ) : (
            <p className="draft-note draft-empty">Nothing from them yet, so there is nothing to reply to.</p>
          )}
          {draftNote && <p className="draft-note draft-empty">{draftNote}</p>}
          <div className="wa-footer">
            <span>Replies go out only when you press Send.</span>
            <button onClick={() => onWebsite("whatsapp")}>Open WhatsApp</button>
          </div>
        </div>
      );
    }
    return <ChatPanel messages={messages} status={status} onSend={onSend} />;
  }

  return (
    <div className="inbox">
      {/* LEFT: sources and quick actions */}
      <section className="inbox-side">
        <div className="inbox-title">
          <Icon name="chat" size={22} />
          <div>
            <h2>Unified Chat</h2>
            <p>Your messages in one place.</p>
          </div>
        </div>

        <div className="inbox-sources">
          {SOURCES.map((source) => {
            let badge = counts[source.key];
            if (source.key === "instagram") badge = "Not connected";
            if (source.key === "whatsapp" && !wa.ok) badge = "Not connected";
            if (source.key === "gmail" && !gmail.ok) badge = "Not connected";
            return (
              <button
                key={source.key}
                className={filter === source.key ? "active" : ""}
                onClick={() => setFilter(source.key)}
              >
                {source.key === "all" ? <Icon name="chat" /> : <Brand name={source.key} />}
                <span>{source.label}</span>
                <em>{badge}</em>
              </button>
            );
          })}
        </div>

        <div className="inbox-actions">
          <h3>Quick Actions</h3>
          <button onClick={refreshAll}>
            <Icon name="sparkle" /> Refresh Inbox
          </button>
          <button onClick={restartBackend}>
            <Icon name="bolt" /> Restart Backend
          </button>
          {backendNote && <p className="inbox-note">{backendNote}</p>}
          <button onClick={() => onWebsite("gmail")}>
            <Icon name="globe" /> Open Gmail
          </button>
          <button onClick={() => onWebsite("whatsapp")}>
            <Icon name="globe" /> Open WhatsApp
          </button>
          <button onClick={() => onSend("summarize my unread emails")}>
            <Icon name="pencil" /> Ask NEXA about mail
          </button>
        </div>
      </section>

      {/* MIDDLE: conversation list */}
      <section className="inbox-list">
        <div className="inbox-search">
          <Icon name="search" size={18} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search conversations..."
          />
        </div>

        {filter === "instagram" && (
          <div className="inbox-empty">
            <Brand name="instagram" />
            <strong>Instagram is not connected</strong>
            <p>NEXA cannot read these messages yet, so nothing is shown.</p>
          </div>
        )}

        {visibleNexa && (
          <button
            className={`inbox-row ${selected.kind === "nexa" ? "selected" : ""}`}
            onClick={() => setSelected({ kind: "nexa" })}
          >
            <span className="inbox-avatar nx">✦</span>
            <span className="inbox-text">
              <strong>{visibleNexa.title}</strong>
              <small>{visibleNexa.preview}</small>
            </span>
            <span className="inbox-time">{visibleNexa.time}</span>
          </button>
        )}

        {showWa && wa.loading && waItems.length === 0 && (
          <p className="inbox-note">Checking WhatsApp…</p>
        )}

        {showWa && !wa.loading && !wa.ok && (
          <div className="inbox-empty">
            <Brand name="whatsapp" />
            <strong>WhatsApp</strong>
            <p>{wa.error}</p>
          </div>
        )}

        {showWa &&
          visibleWa.map((item) => (
            <button
              key={`wa-${item.id}`}
              className={`inbox-row ${selected.kind === "wa" && selected.id === item.id ? "selected" : ""}`}
              onClick={() => setSelected({ kind: "wa", id: item.id })}
            >
              <span className="inbox-avatar wa" style={{ background: avatarColor(item.title) }}>
                {initial(item.title)}
              </span>
              <span className="inbox-text">
                <strong>{item.title}</strong>
                <small>{item.preview}</small>
              </span>
              <span className="inbox-time">
                {item.time}
                {openDraft("whatsapp", item.id) && <i className="draft-pill">Draft</i>}
              </span>
            </button>
          ))}

        {showEmails && gmail.loading && emailItems.length === 0 && (
          <p className="inbox-note">Checking Gmail…</p>
        )}

        {showEmails && !gmail.loading && !gmail.ok && (
          <div className="inbox-empty">
            <Brand name="gmail" />
            <strong>Gmail</strong>
            <p>{gmail.error}</p>
          </div>
        )}

        {showEmails &&
          visibleEmails.map((item) => (
            <button
              key={`${item.id}-${item.title}`}
              className={`inbox-row ${
                selected.kind === "email" && selected.id === item.id ? "selected" : ""
              }`}
              onClick={() => setSelected({ kind: "email", id: item.id })}
            >
              <span className="inbox-avatar gm">{initial(item.title)}</span>
              <span className="inbox-text">
                <strong>{item.title}</strong>
                <small>{item.preview}</small>
              </span>
              <span className="inbox-time">{item.date.split(" ").slice(0, 4).join(" ")}</span>
            </button>
          ))}
      </section>

      {/* RIGHT: selected conversation */}
      <section className="inbox-detail">{renderDetail()}</section>
    </div>
  );
}
