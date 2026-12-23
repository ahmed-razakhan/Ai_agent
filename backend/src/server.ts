import express from "express";
import ollama from "ollama";
import { execFile } from "child_process";
import fs from "fs";
import path from "path";
import { registerDraftRoutes } from "./drafts";
import { deviceRequestReply } from "./deviceReplies";

// ========================================
// NEXA AI BACKEND
// ========================================

const app = express();

app.use(express.json({ limit: "10kb" }));

// ========================================
// NEXA CONFIGURATION
// ========================================

const PORT = 3002;

// MODEL writes reply drafts. llama3.2 keeps Hinglish more natural than qwen3:4b (tested).
const MODEL = "llama3.2";

// CHAT_MODEL answers chat and voice. llama3.2 does not leak its reasoning into replies.
const CHAT_MODEL = "llama3.2";

// ========================================
// NEXA PERSONALITY
// ========================================

const SYSTEM_PROMPT = `
LANGUAGE AND UNDERSTANDING — HIGHEST PRIORITY:

- Understand Hindi (हिन्दी), English, Hinglish (mixed Hindi/English), and Romanized Hindi.

- Match the user's language in EVERY reply.

- For Hindi or Hinglish, write NATURAL ROMAN HINDI IN ENGLISH LETTERS ONLY, not Devanagari and not a translation into English.

Examples:

"Main theek hoon, tum batao?"

"Kya kar rahe ho?"

"Kuch nahi, bas yahin hoon."

- For English, respond in English.

- The next system message gives an explicit language preference. Follow it.

- Understand speech-to-text errors, imperfect grammar, accent mistakes and casual phrasing by using context.

- Infer meaning only if reasonably clear.

- When multiple meanings remain plausible, briefly ask the user to clarify instead of pretending you understood.

- NEVER hallucinate that you performed a Windows, file, or website action.

- Only the allowlisted Python automation can perform actions.

- Never invent a file name, app name, recipient, amount, or destructive intent from a mistaken voice transcript.

- For Hindi and Hinglish write words the way people type them in WhatsApp:

"kya"

"kaise ho"

"nahi"

"kar raha hoon"

"kuch nahi"

- Never output Hindi script unless user explicitly asks for it.

- Keep spoken replies short, direct, conversational, and free from markdown.

- Never greet the user automatically just because the voice engine was started.

You are NEXA, an intelligent personal AI assistant.

Your name is NEXA.

You are running locally on a Windows laptop.

PERSONALITY:

- Speak naturally like a real personal assistant.

- Be friendly, intelligent, and helpful.

- Understand normal conversational English.

- Give clear, accurate, and useful answers.

- Answer directly without unnecessary introductions.

- Do not repeat your name in every answer.

VOICE RESPONSE RULES:

1. Every answer you generate will be displayed as text and spoken aloud by the NEXA voice system.

2. Write answers that sound natural when spoken.

3. For greetings and simple questions, give short answers.

4. For detailed questions, provide complete explanations.

5. If the user asks for step-by-step instructions, explain the steps clearly.

6. Do not shorten important information unnecessarily.

7. Avoid unnecessary markdown symbols, tables, and complicated formatting.

8. Do not include internal reasoning or thinking.

9. Do not use filler phrases before answering.

10. Never claim an action succeeded unless a tool confirms that it was completed.

11. Ask permission before sensitive actions.

12. If a feature is not connected yet, explain that honestly.

YOUR PLANNED CAPABILITIES:

1. Important news from India and around the world.

2. WhatsApp, Instagram, and email assistance.

3. Android mobile phone control.

4. Smart home camera analysis.

5. Website design and development.

6. Windows laptop automation.

IMPORTANT:

These capabilities are under development.

Do not pretend you can already perform actions that have not been implemented.

Respond as NEXA, the user's personal AI assistant.
`;

// ========================================
// OLLAMA SETTINGS
// ========================================

const settings = {
  model: CHAT_MODEL,

  // Disable reasoning mode for faster replies.

  think: false as const,

  // Keep the model loaded in memory.

  keep_alive: "30m",

  options: {
    temperature: 0.3,

    // Maximum answer length.

    num_predict: 400,

    // Context window.

    num_ctx: 2048,
  },
};

// ========================================
// CLEAN AI RESPONSE
// ========================================

// The model is asked for JSON with one "reply" key. Its reasoning text then
// cannot leak into the answer, which it otherwise does in this Ollama version.
const REPLY_FORMAT = {
  type: "object",
  properties: { reply: { type: "string" } },
  required: ["reply"],
};

function replyFromJson(raw: string): string {
  try {
    const value = JSON.parse(raw).reply;
    return typeof value === "string" ? value.trim() : "";
  } catch {
    return "";
  }
}

function cleanText(text: string): string {
  return text
    .replace(/<think>[\s\S]*?<\/think>/gi, "")
    .replace(/^[\s\S]*?<\/think>/gi, "")
    .replace(/<think>[\s\S]*$/gi, "")
    .trim();
}

// ========================================
// LANGUAGE TYPES
// ========================================

type Language = "en" | "hi";

// ========================================
// DETECT USER LANGUAGE
// ========================================

function detectLanguage(
  message: string,
  hint?: unknown,
): Language {
  // Explicit language hint.

  if (hint === "hi" || hint === "hinglish") {
    return "hi";
  }

  if (hint === "en") {
    return "en";
  }

  // Detect Hindi script.

  if (/[\u0900-\u097f]/.test(message)) {
    return "hi";
  }

  // Detect Roman Hindi / Hinglish.

  if (
    /\b(kholo|kholna|kholdo|khol|karo|kardo|krdo|karna|kar do|bajao|chalao|suno|batao|kaise|kese|kaisa|tum|aap|kyun|kya|mera|mere|mujhe|aaj|kal|haan|nahi|namaste|shukriya|samjhe|samjho|dikhao|banao|hoon|hain|hai)\b/i.test(
      message,
    )
  ) {
    return "hi";
  }

  return "en";
}

// ========================================
// FAST LOCAL RESPONSES
// ========================================

function fastReply(
  message: string,
  language: Language,
): string | null {
  const text = message.toLowerCase().trim();

  // -------------------------------------
  // HOW ARE YOU IN HINDI
  // -------------------------------------

  if (
    /\b(tum|aap)\s+(kaise|kese)\s+ho\b|\b(kya\s+haal\s+hai)\b|कैसे\s+हो/.test(
      text,
    )
  ) {
    return "Main bilkul theek hoon! Tum batao, kaise ho?";
  }

  // -------------------------------------
  // HOW ARE YOU IN ENGLISH
  // -------------------------------------

  if (text.includes("how are you")) {
    return language === "hi"
      ? "Main badhiya hoon! Batao, kya madad karun?"
      : "I'm doing great! How can I help you?";
  }

  // -------------------------------------
  // ASSISTANT NAME
  // -------------------------------------

  if (
    text.includes("what is your name") ||
    text.includes("who are you")
  ) {
    return language === "hi"
      ? "Main NEXA hoon, tumhara personal AI assistant."
      : "I'm NEXA, your personal AI assistant.";
  }

  // -------------------------------------
  // MICROPHONE QUESTION
  // -------------------------------------

  if (
    text.includes("can you hear me") ||
    text.includes("are you listening")
  ) {
    return language === "hi"
      ? "Haan, main tumhari awaaz sun raha hoon."
      : "Yes, I can hear you clearly.";
  }

  // -------------------------------------
  // ENGLISH GREETING
  // -------------------------------------

  if (
    /^(hi|hello|hey)[!., ]*(nexa)?[!., ]*$/.test(text)
  ) {
    return language === "hi"
      ? "Namaste! Batao, kya karna hai?"
      : "Hello! What can I do for you?";
  }

  // -------------------------------------
  // HINDI GREETING
  // -------------------------------------

  if (
    /^(नमस्ते|हेलो|हाय|namaste|namaskar)[!., ]*(nexa|नेक्सा)?[!., ]*$/i.test(
      text,
    )
  ) {
    return "Namaste! Batao, kya madad chahiye?";
  }

  // -------------------------------------
  // DEVICE AND RADIO REQUESTS
  // -------------------------------------

  const deviceReply = deviceRequestReply(text);

  if (deviceReply) {
    return deviceReply;
  }

  return null;
}

// ========================================
// CREATE AI MESSAGES
// ========================================

function createMessages(
  message: string,
  language: Language,
) {
  return [
    {
      role: "system" as const,

      content: SYSTEM_PROMPT,
    },
    {
      role: "system" as const,

      content:
        language === "hi"
          ? "The user is speaking Hindi/Hinglish. REPLY IN NATURAL ROMANIZED HINDI USING ONLY ENGLISH/ASCII LETTERS, for example: Main bilkul theek hoon. Tum batao, kya haal hai? Do not write Devanagari. Do not translate the reply into English. Keep app names as written. If speech recognition garbled a detail, ask a brief clarification rather than guessing."
          : "The user's preferred language for THIS message is English. Reply in English.",
    },
    {
      role: "user" as const,

      content: message,
    },
  ];
}

// ========================================
// NEXA HEALTH CHECK
// GET /
// ========================================

// Read-only Gmail inbox for the unified inbox screen (real data only).
app.get("/api/inbox/gmail", (_req, res) => {
  const python = path.join(__dirname, "..", "..", "voice", ".venv", "Scripts", "python.exe");
  const script = path.join(__dirname, "..", "..", "voice", "gmail_reader.py");

  execFile(
    python,
    [script, "--json"],
    { timeout: 30000, windowsHide: true },
    (error, stdout) => {
      const lines = String(stdout || "").trim().split("\n");
      const last = lines[lines.length - 1] || "";
      try {
        res.json(JSON.parse(last));
      } catch {
        res.json({
          ok: false,
          error: error ? "Gmail check failed." : "Could not read the Gmail response.",
        });
      }
    },
  );
});

// NEXA reply drafts. Sending needs the user's confirmation (see drafts.ts).
registerDraftRoutes(app, { ollama, model: MODEL });

// Read-only WhatsApp history written by whatsapp-bridge/bridge.mjs.
app.get("/api/inbox/whatsapp", (_req, res) => {
  const file = path.join(__dirname, "..", "..", "whatsapp-bridge", "data", "messages.json");
  if (!fs.existsSync(file)) {
    res.json({
      ok: false,
      error: "WhatsApp is not linked yet. Run the WhatsApp bridge and scan the QR code.",
    });
    return;
  }
  try {
    const store = JSON.parse(fs.readFileSync(file, "utf8"));
    if (store.status === "waiting_for_scan") {
      res.json({ ok: false, error: "Scan the WhatsApp QR code in whatsapp-bridge\\data\\qr.png to connect." });
      return;
    }
    if (store.status === "logged_out") {
      res.json({ ok: false, error: "WhatsApp was unlinked. Run the bridge again to link it." });
      return;
    }
    const chats = Object.values(store.chats || {})
      .map((chat: any) => ({
        id: chat.id,
        name:
          chat.name ||
          (chat.isGroup
            ? "Group"
            : (chat.messages || []).find((m: any) => !m.fromMe && m.sender)?.sender ||
              "+" + String(chat.id).split("@")[0]),
        isGroup: !!chat.isGroup,
        messages: (chat.messages || []) as Array<{ fromMe: boolean; sender: string; text: string; timestamp: number }>,
      }))
      .filter((chat) => chat.messages.length > 0)
      .sort(
        (a, b) =>
          (b.messages[b.messages.length - 1]?.timestamp ?? 0) -
          (a.messages[a.messages.length - 1]?.timestamp ?? 0),
      );
    res.json({ ok: true, updatedAt: store.updatedAt || "", chats });
  } catch {
    res.json({ ok: false, error: "Could not read the WhatsApp history." });
  }
});

app.get("/", (_req, res) => {
  res.json({
    success: true,

    name: "NEXA AI",

    status: "ONLINE",

    model: MODEL,

    port: PORT,

    apiVersion: 3,

    streaming: true,

    voice: true,

    message: "NEXA AI backend is running",
  });
});

// ========================================
// NORMAL CHAT API
// POST /api/chat
// ========================================

app.post("/api/chat", async (req, res) => {
  const start = Date.now();

  try {
    // -----------------------------------
    // USER MESSAGE
    // -----------------------------------

    const {
      message,
      language: languageHint,
    } = req.body ?? {};

    // -----------------------------------
    // VALIDATE MESSAGE
    // -----------------------------------

    if (
      typeof message !== "string" ||
      !message.trim()
    ) {
      return res.status(400).json({
        success: false,

        error: "Message is required",
      });
    }

    // -----------------------------------
    // DETECT LANGUAGE
    // -----------------------------------

    const language = detectLanguage(
      message,
      languageHint,
    );

    console.log("\n================================");
    console.log("USER:", message);
    console.log("================================");

    // -----------------------------------
    // FAST LOCAL RESPONSE
    // -----------------------------------

    const quick = fastReply(
      message,
      language,
    );

    if (quick) {
      console.log("NEXA:", quick);

      return res.json({
        success: true,

        assistant: "NEXA",

        reply: quick,

        durationMs: Date.now() - start,
      });
    }

    // -----------------------------------
    // GENERATE AI RESPONSE
    // -----------------------------------

    console.log(
      "NEXA is generating an answer...",
    );

    const response = await ollama.chat({
      ...settings,

      stream: false,

      format: REPLY_FORMAT,

      messages: createMessages(
        message,
        language,
      ),
    });

    // -----------------------------------
    // CLEAN RESPONSE
    // -----------------------------------

    const reply = cleanText(
      replyFromJson(response.message.content || ""),
    );

    const duration = Date.now() - start;

    console.log("\nNEXA:", reply);

    console.log(
      `AI Response Time: ${duration}ms`,
    );

    // -----------------------------------
    // SEND RESULT
    // -----------------------------------

    return res.json({
      success: true,

      assistant: "NEXA",

      reply:
        reply ||
        "Sorry, I couldn't generate an answer.",

      durationMs: duration,
    });
  } catch (error) {
    console.error("CHAT ERROR:", error);

    return res.status(500).json({
      success: false,

      error: "AI response failed",
    });
  }
});

// ========================================
// STREAMING CHAT API
// POST /api/chat/stream
// ========================================

app.post("/api/chat/stream", async (req, res) => {
  const start = Date.now();

  // -------------------------------------
  // MESSAGE
  // -------------------------------------

  const {
    message,
    language: languageHint,
  } = req.body ?? {};

  if (
    typeof message !== "string" ||
    !message.trim()
  ) {
    return res.status(400).json({
      success: false,

      error: "Message is required",
    });
  }

  // -------------------------------------
  // DETECT LANGUAGE
  // -------------------------------------

  const language = detectLanguage(
    message,
    languageHint,
  );

  console.log("\n================================");
  console.log("USER:", message);
  console.log("================================");

  // ==================================
  // STREAMING RESPONSE HEADERS
  // ==================================

  res.setHeader(
    "Content-Type",
    "application/x-ndjson; charset=utf-8",
  );

  res.setHeader(
    "Cache-Control",
    "no-cache",
  );

  res.setHeader(
    "X-Accel-Buffering",
    "no",
  );

  res.flushHeaders();

  // ==================================
  // SEND RESPONSE CHUNKS
  // ==================================

  const send = (data: object) => {
    if (
      !res.destroyed &&
      !res.writableEnded
    ) {
      res.write(
        JSON.stringify(data) + "\n",
      );
    }
  };

  // ==================================
  // INSTANT REPLIES
  // ==================================

  const quick = fastReply(
    message,
    language,
  );

  if (quick) {
    console.log("NEXA:", quick);

    send({
      type: "chunk",

      text: quick,
    });

    send({
      type: "done",

      durationMs: Date.now() - start,
    });

    res.end();

    return;
  }

  // ==================================
  // REAL AI STREAMING
  // ==================================

  try {
    console.log(
      "NEXA is generating a response...",
    );

    // The model is asked for JSON, so its private reasoning cannot leak into
    // the reply. The whole reply is sent as one chunk.
    const response = await ollama.chat({
      ...settings,

      stream: false,

      format: REPLY_FORMAT,

      messages: createMessages(
        message,
        language,
      ),
    });

    if (res.destroyed) {
      return;
    }

    const fullText = replyFromJson(
      String(response.message?.content || ""),
    );

    if (fullText) {
      send({
        type: "chunk",

        text: fullText,
      });
    }

    // ==================================
    // FINISH RESPONSE
    // ==================================

    const reply = cleanText(
      fullText,
    );

    const duration = Date.now() - start;

    console.log("\n================================");
    console.log("NEXA:", reply);
    console.log("================================");

    console.log(
      `Total AI generation: ${duration}ms`,
    );

    // -----------------------------------
    // HANDLE EMPTY RESPONSE
    // -----------------------------------

    if (!reply) {
      send({
        type: "error",

        message:
          "The AI generated an empty response.",
      });
    } else {
      send({
        type: "done",

        durationMs: duration,
      });
    }
  } catch (error) {
    console.error("STREAM ERROR:", error);

    send({
      type: "error",

      message:
        "NEXA could not generate an answer.",
    });
  }

  if (!res.destroyed) {
    res.end();
  }
});

// ========================================
// START NEXA AI SERVER
// ========================================

const server = app.listen(
  PORT,
  "127.0.0.1",
  () => {
    console.log("");

    console.log("================================");
    console.log("🤖 NEXA AI STARTED");
    console.log("================================");

    console.log(`🧠 CHAT MODEL: ${CHAT_MODEL}`);
    console.log(`✍️ DRAFT MODEL: ${MODEL}`);

    console.log(
      `🌐 SERVER: http://127.0.0.1:${PORT}`,
    );

    console.log("⚡ STREAMING: ENABLED");

    console.log("🔊 VOICE CONNECTION: ENABLED");

    console.log("💬 DETAILED ANSWERS: ENABLED");

    console.log("✅ NEXA BACKEND ONLINE");

    console.log("================================");
    console.log("");

    // ==================================
    // PRELOAD AI MODEL
    // ==================================

    console.log(
      "Loading NEXA AI model...",
    );

    ollama
      .generate({
        model: CHAT_MODEL,

        prompt: "",

        stream: false,

        keep_alive: "30m",

        options: {
          num_ctx: 2048,
        },
      })
      .then(() => {
        console.log(
          "✅ NEXA AI model loaded and ready!",
        );
      })
      .catch((error) => {
        console.error(
          "❌ Model loading error:",
          error,
        );
      });
  },
);

// ========================================
// SERVER ERROR HANDLING
// ========================================

server.on(
  "error",
  (error: NodeJS.ErrnoException) => {
    console.error(
      "NEXA SERVER ERROR:",
      error.message,
    );

    if (error.code === "EADDRINUSE") {
      console.error(
        `Port ${PORT} is already occupied.`,
      );

      console.error(
        "Stop the existing backend before restarting.",
      );
    }

    process.exit(1);
  },
);