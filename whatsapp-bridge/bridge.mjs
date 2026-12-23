// NEXA WhatsApp bridge (READ-ONLY).
//
// Links to your WhatsApp as a linked device (QR code), keeps a short local
// history of recent chats in data/messages.json, and shows it in NEXA.
// It sends a message only when NEXA asks on 127.0.0.1:3004, and NEXA asks only
// after you press Send. It never sends on its own and never sends read receipts.
// WhatsApp does not allow unofficial clients; use at your own risk.

import http from "node:http";
import makeWASocket, {
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
} from "@whiskeysockets/baileys";
import pino from "pino";
import qrcode from "qrcode";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const AUTH_DIR = path.join(here, "auth"); // link secrets, never share
const DATA_DIR = path.join(here, "data");
const STORE_FILE = path.join(DATA_DIR, "messages.json");
const QR_FILE = path.join(DATA_DIR, "qr.png");
const MAX_MESSAGES_PER_CHAT = 30;
const MAX_CHATS = 200;

fs.mkdirSync(DATA_DIR, { recursive: true });
const logger = pino({ level: "silent" });

// In-memory copy of what is saved to data/messages.json.
let store = { status: "starting", updatedAt: "", chats: {} };
let names = {}; // contact id -> display name
let currentSock = null; // the live WhatsApp connection, used only for approved sends
let saveTimer = null;

function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveStore, 1000);
}

function saveStore() {
  // Keep only the most recent chats.
  const entries = Object.entries(store.chats)
    .sort(([, a], [, b]) => lastTime(b) - lastTime(a))
    .slice(0, MAX_CHATS);
  store.chats = Object.fromEntries(entries);
  store.updatedAt = new Date().toISOString();
  const tmp = STORE_FILE + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(store));
  fs.renameSync(tmp, STORE_FILE);
}

function lastTime(chat) {
  const last = chat.messages[chat.messages.length - 1];
  return last ? last.timestamp : 0;
}

function setStatus(status) {
  store.status = status;
  scheduleSave();
}

// Unwrap disappearing / view-once wrappers, then pull out readable text.
function textOf(message) {
  const m =
    message?.ephemeralMessage?.message ||
    message?.viewOnceMessage?.message ||
    message?.viewOnceMessageV2?.message ||
    message ||
    {};
  if (m.conversation) return m.conversation;
  if (m.extendedTextMessage?.text) return m.extendedTextMessage.text;
  if (m.imageMessage) return `[Photo] ${m.imageMessage.caption || ""}`.trim();
  if (m.videoMessage) return `[Video] ${m.videoMessage.caption || ""}`.trim();
  if (m.audioMessage) return "[Voice message]";
  if (m.documentMessage) return `[Document] ${m.documentMessage.fileName || ""}`.trim();
  if (m.stickerMessage) return "[Sticker]";
  if (m.contactMessage) return `[Contact] ${m.contactMessage.displayName || ""}`.trim();
  if (m.locationMessage) return "[Location]";
  return null; // reactions, protocol messages, etc. are skipped
}

function addMessage(wa) {
  const chatId = wa.key?.remoteJid;
  if (!chatId || chatId === "status@broadcast") return;
  const text = textOf(wa.message);
  if (!text) return;

  let chat = store.chats[chatId];
  if (!chat) {
    chat = store.chats[chatId] = {
      id: chatId,
      name: names[chatId] || "",
      isGroup: chatId.endsWith("@g.us"),
      messages: [],
    };
  }
  const id = wa.key.id;
  if (chat.messages.some((m) => m.id === id)) return;

  const fromMe = !!wa.key.fromMe;
  // A person's own name, sent with their message, is the best name we have
  // for a one-to-one chat until the saved contact name arrives.
  if (!fromMe && !chat.isGroup && !chat.name && wa.pushName) {
    chat.name = wa.pushName;
  }
  chat.messages.push({
    id,
    fromMe,
    sender: fromMe ? "You" : wa.pushName || "",
    text,
    timestamp: Number(wa.messageTimestamp) || 0,
  });
  chat.messages.sort((a, b) => a.timestamp - b.timestamp);
  if (chat.messages.length > MAX_MESSAGES_PER_CHAT) {
    chat.messages = chat.messages.slice(-MAX_MESSAGES_PER_CHAT);
  }
  scheduleSave();
}

function rememberName(id, name) {
  if (!id || !name) return;
  names[id] = name;
  // Saved contact names from WhatsApp replace earlier guesses.
  if (store.chats[id] && store.chats[id].name !== name) {
    store.chats[id].name = name;
    scheduleSave();
  }
}

async function showQr(qr) {
  await qrcode.toFile(QR_FILE, qr, { width: 360 });
  console.log("\n[WhatsApp] Scan this code on your phone:");
  console.log("  WhatsApp > Settings > Linked devices > Link a device");
  console.log(`  (image also saved to ${QR_FILE})\n`);
  console.log(await qrcode.toString(qr, { type: "terminal", small: true }));
}

async function start() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestBaileysVersion();

  const sock = makeWASocket({
    version,
    auth: state,
    logger,
    browser: ["NEXA", "Desktop", "1.0"],
    markOnlineOnConnect: false,
    syncFullHistory: false,
  });

  currentSock = sock;

  sock.ev.on("creds.update", saveCreds);

  sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      setStatus("waiting_for_scan");
      await showQr(qr);
    }
    if (connection === "open") {
      setStatus("connected");
      if (fs.existsSync(QR_FILE)) fs.unlinkSync(QR_FILE);
      console.log("[WhatsApp] Connected. Reading recent chats (read-only).");
    }
    if (connection === "close") {
      const code = lastDisconnect?.error?.output?.statusCode;
      if (code === DisconnectReason.connectionReplaced) {
        // Another copy of the bridge took over this login. Reconnecting
        // would make the two copies fight forever, so stop this one.
        console.log("[WhatsApp] Another bridge window took over this login. Close the extra window and run the bridge once.");
        process.exit(0);
      }
      if (code === DisconnectReason.loggedOut) {
        setStatus("logged_out");
        console.log("[WhatsApp] Logged out. Delete the auth folder and run again to link.");
        return;
      }
      setStatus("reconnecting");
      console.log("[WhatsApp] Connection closed, reconnecting...");
      setTimeout(() => start().catch(console.error), 3000);
    }
  });

  sock.ev.on("contacts.upsert", (contacts) => {
    for (const c of contacts) rememberName(c.id, c.name || c.notify);
  });

  sock.ev.on("chats.upsert", (chats) => {
    for (const c of chats) rememberName(c.id, c.name);
  });

  sock.ev.on("messaging-history.set", ({ chats, contacts, messages }) => {
    for (const c of contacts || []) rememberName(c.id, c.name || c.notify);
    for (const c of chats || []) rememberName(c.id, c.name);
    for (const m of messages || []) addMessage(m);
  });

  sock.ev.on("messages.upsert", ({ messages }) => {
    for (const m of messages) addMessage(m);
  });
}

// Local-only sender. NEXA calls it after you press Send, and nothing else does.
const SEND_PORT = 3004;

function readBody(request) {
  return new Promise((resolve, reject) => {
    let data = "";
    request.on("data", (chunk) => {
      data += chunk;
      if (data.length > 10000) {
        reject(new Error("Body too large"));
        request.destroy();
      }
    });
    request.on("end", () => resolve(data));
    request.on("error", reject);
  });
}

http
  .createServer(async (request, response) => {
    const reply = (status, body) => {
      response.writeHead(status, { "Content-Type": "application/json" });
      response.end(JSON.stringify(body));
    };

    if (request.method !== "POST" || request.url !== "/send") {
      return reply(404, { ok: false, error: "Not found." });
    }

    try {
      const { jid, text } = JSON.parse(await readBody(request));

      // "@lid" is how WhatsApp now addresses many contacts; NEXA's chats use it too.
      if (typeof jid !== "string" || !(jid.endsWith("@s.whatsapp.net") || jid.endsWith("@g.us") || jid.endsWith("@lid"))) {
        return reply(400, { ok: false, error: "Bad recipient." });
      }
      if (typeof text !== "string" || !text.trim() || text.length > 1000) {
        return reply(400, { ok: false, error: "The message is empty or too long." });
      }
      if (store.status !== "connected" || !currentSock) {
        return reply(503, { ok: false, error: "WhatsApp is not connected in the bridge window." });
      }

      // Show the sent message in NEXA at once. WhatsApp's own copy comes back
      // later and is skipped as a duplicate, because addMessage checks the id.
      const sent = await currentSock.sendMessage(jid, { text });
      if (sent) addMessage(sent);
      return reply(200, { ok: true });
    } catch {
      return reply(500, { ok: false, error: "The bridge could not send the message." });
    }
  })
  .listen(SEND_PORT, "127.0.0.1", () => {
    console.log(`[WhatsApp] Send service on 127.0.0.1:${SEND_PORT} (used only after you press Send).`);
  });

// Start with what was saved before, if any.
if (fs.existsSync(STORE_FILE)) {
  try {
    store = JSON.parse(fs.readFileSync(STORE_FILE, "utf8"));
  } catch {
    store = { status: "starting", updatedAt: "", chats: {} };
  }
}

start().catch((error) => {
  console.error("[WhatsApp] Failed to start:", error);
  process.exit(1);
});
