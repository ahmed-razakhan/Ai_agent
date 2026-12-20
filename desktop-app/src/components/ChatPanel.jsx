import React, { useState, useEffect, useRef } from "react";

export default function ChatPanel({ messages, status, onSend }) {
  const [input, setInput] = useState("");

  const chatRef = useRef(null);

  useEffect(() => {
    if (chatRef.current) {
      chatRef.current.scrollTop = chatRef.current.scrollHeight;
    }
  }, [messages]);

  const sendMessage = (event) => {
    event.preventDefault();

    const message = input.trim();

    if (!message) return;

    onSend(message);

    setInput("");
  };

  const suggestions = [
    {
      label: "Open Chrome",
      command: "open chrome",
    },
    {
      label: "Play Music",
      command: "play Kesariya",
    },
    {
      label: "Create Folder",
      command: "create a folder named NEXA Test on Desktop",
    },
    {
      label: "Screenshot",
      command: "take a screenshot",
    },
  ];

  return (
    <section className="chat-panel">
      <div className="chat-header">
        <div>
          <span className="section-label">CONVERSATION</span>

          <h2>
            Chat with NEXA
            <span> ✦</span>
          </h2>
        </div>

        <div className="ai-badge">
          <span />
          LOCAL AI
        </div>
      </div>

      {/* MESSAGES */}

      <div className="chat-messages" ref={chatRef}>
        {messages.length === 0 ? (
          <div className="chat-empty">
            <div className="chat-empty-symbol">✦</div>

            <h3>Anything on your mind?</h3>

            <p>
              Ask me anything, open applications, play music, or create files.
            </p>

            <span className="section-label">TRY ASKING</span>

            <div className="suggestion-list">
              {suggestions.map((item) => (
                <button key={item.label} onClick={() => onSend(item.command)}>
                  {item.label}

                  <span>→</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((message) => (
            <div
              key={message.id}
              className={`message-row ${
                message.role === "user" ? "user-message" : "ai-message"
              }`}
            >
              <div className="message-avatar">
                {message.role === "user" ? "Y" : "✦"}
              </div>

              <div className="message-content">
                <div className="message-meta">
                  <strong>{message.role === "user" ? "You" : "NEXA"}</strong>

                  <span>{message.time}</span>
                </div>

                <div className="message-bubble">{message.text}</div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* QUICK COMMANDS */}

      <div className="chat-quick-actions">
        <button onClick={() => onSend("open chrome")}>◉ Open Chrome</button>

        <button onClick={() => onSend("open downloads")}>▣ Show Files</button>
      </div>

      {/* INPUT */}

      <form className="chat-input" onSubmit={sendMessage}>
        <input
          type="text"
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask NEXA anything..."
          maxLength={2000}
        />

        <button type="submit" disabled={!input.trim()} title="Send message">
          ➤
        </button>
      </form>

      <div className="chat-bottom-status">
        <span>✦</span>

        <span>
          {status === "LISTENING"
            ? "NEXA is listening to you"
            : status === "THINKING"
              ? "NEXA is thinking"
              : status === "SPEAKING"
                ? "NEXA is speaking"
                : status === "MUTED"
                  ? "Voice paused"
                  : "Your personal AI assistant"}
        </span>
      </div>
    </section>
  );
}
