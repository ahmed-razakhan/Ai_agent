const {
  app,
  BrowserWindow,
  ipcMain,
  globalShortcut,
  shell,
  dialog,
} = require("electron");

const path = require("path");
const fs = require("fs");
const http = require("http");

const { spawn } = require("child_process");

// =====================================================
// PATHS
// =====================================================

const ROOT = path.resolve(__dirname, "../..");

const PYTHON = path.join(ROOT, "voice", ".venv", "Scripts", "python.exe");

const VOICE = path.join(ROOT, "voice", "nexa_voice.py");

// =====================================================
// DIAGNOSTICS
// =====================================================

// Limited diagnostic log: speech timings, microphone
// state and errors.
// Spoken commands are intentionally not saved to disk.

const DIAGNOSTICS = path.join(ROOT, "nexa-voice-debug.log");

function logDiagnostic(value) {
  // Do not store speech transcripts. Only save status/decisions.
  if (!/^(?:\[MIC\]|\[SPEED\]|\[ERROR\]|\[STATE\]|\[VOICE\])/.test(value)) {
    return;
  }

  let safeValue = value;
  if (value.startsWith("[VOICE]")) {
    // Redact quotes that can contain transcribed personal speech.
    safeValue = value.replace(/(['"])(.*?)\1/g, "[transcript hidden]");
  }

  try {
    if (
      fs.existsSync(DIAGNOSTICS) &&
      fs.statSync(DIAGNOSTICS).size > 1024 * 1024
    ) {
      fs.writeFileSync(DIAGNOSTICS, "", "utf8");
    }

    fs.appendFile(
      DIAGNOSTICS,
      `${new Date().toISOString()} ${safeValue}\n`,
      () => {},
    );
  } catch (error) {
    console.error("NEXA diagnostic log:", error.message);
  }
}

// =====================================================
// DEVELOPMENT SETTINGS
// =====================================================

const DEV_URL = "http://127.0.0.1:5173";

const isDev = process.argv.includes("--dev");

// =====================================================
// GLOBAL STATE
// =====================================================

let mainWindow = null;

let voiceProcess = null;

let outputBuffer = "";

let stopping = false;

let muted = false;

// Differentiate an actual exit from an ordinary recognition pause.
let spokenStopRequested = false;
let recoveryCount = 0;
let lastRecovery = 0;

// Unsafe in a loud room until TV false acceptances are resolved. Defaults OFF.
const backgroundListen = process.env.NEXA_BACKGROUND_LISTEN === "1";

// =====================================================
// PREVENT DUPLICATE NEXA INSTANCES
// =====================================================

const hasLock = app.requestSingleInstanceLock();

if (!hasLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    showWindow();
    startVoice();
  });
}

// =====================================================
// SEND DATA TO REACT
// =====================================================

function emit(type, data) {
  if (
    mainWindow &&
    !mainWindow.isDestroyed() &&
    !mainWindow.webContents.isDestroyed()
  ) {
    mainWindow.webContents.send("nexa:event", {
      type,
      data,
    });
  }
}

// =====================================================
// SHOW WINDOW
// =====================================================

function showWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) {
    return;
  }

  if (mainWindow.isMinimized()) {
    mainWindow.restore();
  }

  mainWindow.show();

  mainWindow.focus();
}

// =====================================================
// STOP VOICE COMPLETELY
// =====================================================

function stopVoice(resetState = true) {
  stopping = true;

  const child = voiceProcess;

  // Disconnect the old session immediately.

  voiceProcess = null;

  outputBuffer = "";

  if (child) {
    try {
      // Request a clean Python shutdown.

      if (child.stdin && child.stdin.writable) {
        child.stdin.write("__NEXA_STOP_SESSION__\n");

        child.stdin.end();
      }

      // Stop the process so speech cannot
      // keep running after STOP or X.

      if (!child.killed) {
        child.kill();
      }
    } catch (error) {
      console.error("NEXA voice stop:", error.message);
    }
  }

  emit("level", 0);

  if (resetState) {
    muted = false;

    emit("muted", false);

    emit("state", "READY");
  }

  return {
    ok: true,
  };
}

// =====================================================
// HIDE WINDOW AND STOP VOICE
// =====================================================

function hideWindow() {
  // Default: X/hide stops listening. Explicit background mode can keep it on.
  if (!backgroundListen) {
    stopVoice();
  }

  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.hide();
  }
}

// =====================================================
// WINDOWS + ALT + S
// =====================================================

function toggleWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) {
    return;
  }

  if (mainWindow.isVisible()) {
    // Press shortcut again:
    // Stop everything and hide.

    hideWindow();
  } else {
    // Press shortcut:
    // Open dashboard and start listening.

    showWindow();

    startVoice();
  }
}

// =====================================================
// CHECK VOICE PROCESS
// =====================================================

function isVoiceRunning() {
  return (
    voiceProcess !== null &&
    voiceProcess.exitCode === null &&
    !voiceProcess.killed
  );
}

// =====================================================
// READ PYTHON OUTPUT
// =====================================================

function processLine(line) {
  const value = String(line || "").trim();

  if (!value) {
    return;
  }

  logDiagnostic(value);

  if (value.startsWith("[VOICE]")) {
    console.log(value);
    // Optional for a future React diagnostics panel.
    emit("voice", value);
    return;
  }

  // -------------------------------------
  // STATUS
  // -------------------------------------

  if (value.startsWith("[STATE]")) {
    return emit("state", value.slice(7).trim());
  }

  // -------------------------------------
  // MICROPHONE LEVEL
  // -------------------------------------

  if (value.startsWith("[LEVEL]")) {
    const level = Number(value.slice(7).trim());

    return emit("level", Number.isFinite(level) ? level : 0);
  }

  // -------------------------------------
  // USER TEXT
  // -------------------------------------

  if (value.startsWith("YOU:")) {
    return emit("user", value.slice(4).trim());
  }

  // -------------------------------------
  // NEXA TEXT
  // -------------------------------------

  if (value.startsWith("NEXA:")) {
    return emit("nexa", value.slice(5).trim());
  }

  // -------------------------------------
  // ERRORS
  // -------------------------------------

  if (value.startsWith("[ERROR]")) {
    return emit("error", value.slice(7).trim());
  }

  // -------------------------------------
  // STOP
  // -------------------------------------

  if (value.startsWith("[SESSION_STOP]")) {
    spokenStopRequested = true;
    return emit("state", "STOPPING");
  }

  // -------------------------------------
  // SPEED
  // -------------------------------------

  if (value.startsWith("[SPEED]")) {
    console.log(value);
  }
}

// =====================================================
// START VOICE ENGINE
// =====================================================

function startVoice() {
  // React automatically requests voice startup.
  // Do not start the microphone when hidden.

  if (
    !mainWindow ||
    mainWindow.isDestroyed() ||
    (!mainWindow.isVisible() && !backgroundListen)
  ) {
    return {
      ok: true,
      waitingForWindow: true,
    };
  }

  // Prevent duplicate voice sessions.

  if (isVoiceRunning()) {
    return {
      ok: true,
      alreadyRunning: true,
    };
  }

  // -------------------------------------
  // CHECK PYTHON
  // -------------------------------------

  if (!fs.existsSync(PYTHON)) {
    return {
      ok: false,
      error: `Python missing: ${PYTHON}`,
    };
  }

  // -------------------------------------
  // CHECK VOICE FILE
  // -------------------------------------

  if (!fs.existsSync(VOICE)) {
    return {
      ok: false,
      error: `Voice file missing: ${VOICE}`,
    };
  }

  try {
    stopping = false;
    spokenStopRequested = false;

    muted = false;

    outputBuffer = "";

    // -------------------------------------
    // START PYTHON
    // -------------------------------------

    const child = spawn(PYTHON, ["-u", VOICE], {
      cwd: ROOT,

      windowsHide: true,

      stdio: ["pipe", "pipe", "pipe"],

      env: {
        ...process.env,

        // Print Hindi and English safely.

        PYTHONUNBUFFERED: "1",

        PYTHONUTF8: "1",

        PYTHONIOENCODING: "utf-8",

        // Hide the non-fatal Hugging Face
        // Windows symlink warning.

        HF_HUB_DISABLE_SYMLINKS_WARNING: "1",
      },
    });

    voiceProcess = child;
    console.log(
      `[NEXA] Python PID=${child.pid}; OWNER_ONLY=${process.env.NEXA_OWNER_ONLY || "0"}; ` +
        `WAKE_WORD=${process.env.NEXA_REQUIRE_WAKE_WORD || "default"}`,
    );

    emit("muted", false);

    emit("state", "LOADING VOICE");

    // -------------------------------------
    // PYTHON OUTPUT
    // -------------------------------------

    child.stdout.on("data", (chunk) => {
      // Ignore stopped sessions.

      if (voiceProcess !== child) {
        return;
      }

      outputBuffer += chunk.toString("utf8");

      if (outputBuffer.length > 100000) {
        outputBuffer = outputBuffer.slice(-50000);
      }

      const lines = outputBuffer.split(/\r?\n/);

      outputBuffer = lines.pop() || "";

      for (const line of lines) {
        processLine(line);
      }
    });

    // -------------------------------------
    // PYTHON ERRORS
    // -------------------------------------

    child.stderr.on("data", (chunk) => {
      if (voiceProcess !== child) {
        return;
      }

      const message = chunk.toString("utf8").trim();

      if (message) {
        console.error("NEXA Python:", message);

        emit("error", message.slice(0, 300));
      }
    });

    // -------------------------------------
    // PROCESS ERROR
    // -------------------------------------

    child.on("error", (error) => {
      if (voiceProcess !== child) {
        return;
      }

      voiceProcess = null;

      emit("error", error.message);

      emit("state", "ERROR");
    });

    // -------------------------------------
    // PROCESS CLOSED
    // -------------------------------------

    child.on("close", (code, signal) => {
      if (voiceProcess !== child) {
        return;
      }
      if (outputBuffer.trim()) {
        processLine(outputBuffer);
      }
      voiceProcess = null;
      outputBuffer = "";
      emit("level", 0);

      const expected = stopping || spokenStopRequested;
      if (expected || muted) {
        emit("state", "READY");
      } else {
        const why = `Python voice engine exited unexpectedly (code=${code}, signal=${signal}).`;
        logDiagnostic(`[ERROR] ${why}`);
        console.error(`[NEXA] ${why}`);
        emit("state", "VOICE ERROR");
        emit("error", why + " See D:\\NEXA\\nexa-voice-debug.log");
        // Recover only twice when a visible NEXA window is active.
        // Never restart an explicit spoken STOP, app hide, or manual Stop.
        const now = Date.now();
        if (now - lastRecovery > 60000) recoveryCount = 0;
        lastRecovery = now;
        if (
          code !== 2 &&
          recoveryCount < 2 &&
          mainWindow &&
          !mainWindow.isDestroyed() &&
          mainWindow.isVisible()
        ) {
          recoveryCount += 1;
          setTimeout(() => {
            if (
              !stopping &&
              !muted &&
              !spokenStopRequested &&
              mainWindow &&
              !mainWindow.isDestroyed() &&
              mainWindow.isVisible() &&
              !isVoiceRunning()
            ) {
              console.log(
                `[NEXA] Restarting Python voice engine (attempt ${recoveryCount}/2)`,
              );
              startVoice();
            }
          }, 1500);
        }
      }
      // Keep explicit STOP state until a new startVoice resets it.
    });

    return {
      ok: true,
    };
  } catch (error) {
    voiceProcess = null;

    return {
      ok: false,
      error: error.message,
    };
  }
}

// =====================================================
// PAUSE / RESUME
// =====================================================

function setMute(value) {
  if (value) {
    stopVoice(false);

    muted = true;

    emit("muted", true);

    emit("state", "MUTED");

    return {
      ok: true,
    };
  }

  muted = false;

  emit("muted", false);

  return startVoice();
}

// =====================================================
// SEND CHAT MESSAGE
// =====================================================

function sendMessage(message) {
  const text = String(message || "").trim();

  if (!text) {
    return {
      ok: false,
      error: "Please enter a message.",
    };
  }

  const started = startVoice();

  if (!started.ok || !isVoiceRunning()) {
    return started.ok
      ? {
          ok: false,
          error: "Voice engine is not active.",
        }
      : started;
  }

  try {
    voiceProcess.stdin.write(
      text.replace(/[\r\n]/g, " ").slice(0, 2000) + "\n",
    );

    return {
      ok: true,
    };
  } catch (error) {
    return {
      ok: false,
      error: error.message,
    };
  }
}

// =====================================================
// CREATE PREMIUM REACT WINDOW
// =====================================================

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,

    height: 850,

    minWidth: 850,

    minHeight: 600,

    center: true,

    frame: false,

    transparent: true,

    backgroundColor: "#00000000",

    // START HIDDEN

    show: false,

    autoHideMenuBar: true,

    webPreferences: {
      preload: path.join(__dirname, "preload.js"),

      nodeIntegration: false,

      contextIsolation: true,

      sandbox: true,

      webSecurity: true,
    },
  });

  // -------------------------------------
  // WINDOW SECURITY
  // -------------------------------------

  mainWindow.webContents.setWindowOpenHandler(() => ({
    action: "deny",
  }));

  mainWindow.webContents.on("will-navigate", (event, target) => {
    try {
      const url = new URL(target);

      if (isDev && url.origin === DEV_URL) {
        return;
      }

      if (!isDev && url.protocol === "file:") {
        return;
      }
    } catch {
      // Block unknown navigation.
    }

    event.preventDefault();
  });

  // -------------------------------------
  // LOAD REACT
  // -------------------------------------

  if (isDev) {
    mainWindow.loadURL(DEV_URL);
  } else {
    mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

// =====================================================
// BACKEND (NEXA API on port 3002)
// =====================================================

const BACKEND_DIR = path.join(ROOT, "backend");

const BACKEND_PORT = 3002;

const BACKEND_LOG = path.join(ROOT, "nexa-backend.log");

// The backend process started by this app, if any.
let backendChild = null;

function backendIsUp() {
  return new Promise((resolve) => {
    const request = http.get(
      { host: "127.0.0.1", port: BACKEND_PORT, path: "/", timeout: 1500 },
      (response) => {
        response.resume();
        resolve(response.statusCode === 200);
      },
    );

    request.on("error", () => resolve(false));

    request.on("timeout", () => {
      request.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(maxMs) {
  const started = Date.now();

  while (Date.now() - started < maxMs) {
    if (await backendIsUp()) return true;

    await new Promise((resolve) => setTimeout(resolve, 500));
  }

  return false;
}

function startBackend() {
  const log = fs.openSync(BACKEND_LOG, "a");

  backendChild = spawn("cmd.exe", ["/d", "/s", "/c", "npx tsx src/server.ts"], {
    cwd: BACKEND_DIR,
    windowsHide: true,
    stdio: ["ignore", log, log],
  });

  backendChild.on("exit", () => {
    backendChild = null;
  });

  backendChild.on("error", () => {
    backendChild = null;
  });
}

// Stops whatever is listening on the backend port, including a
// backend that was started by hand in a terminal.
function freeBackendPort() {
  return new Promise((resolve) => {
    const script =
      `Get-NetTCPConnection -LocalPort ${BACKEND_PORT} -State Listen -ErrorAction SilentlyContinue ` +
      "| ForEach-Object { taskkill /PID $_.OwningProcess /T /F | Out-Null }";

    const killer = spawn("powershell.exe", ["-NoProfile", "-Command", script], {
      windowsHide: true,
    });

    killer.on("exit", () => resolve());

    killer.on("error", () => resolve());
  });
}

async function restartBackend() {
  await freeBackendPort();

  await new Promise((resolve) => setTimeout(resolve, 1000));

  startBackend();

  const up = await waitForBackend(30000);

  return up
    ? { ok: true }
    : { ok: false, error: "The backend did not start. See nexa-backend.log in the NEXA folder." };
}

function stopBackendOnQuit() {
  if (backendChild && backendChild.pid) {
    spawn("taskkill", ["/PID", String(backendChild.pid), "/T", "/F"], {
      windowsHide: true,
    });
  }
}

app.on("will-quit", stopBackendOnQuit);

// =====================================================
// WHATSAPP BRIDGE (saves recent chats; send service on port 3004)
// =====================================================

const BRIDGE_DIR = path.join(ROOT, "whatsapp-bridge");

const BRIDGE_PORT = 3004;

const BRIDGE_LOG = path.join(ROOT, "nexa-whatsapp-bridge.log");

// The bridge process started by this app, if any.
let bridgeChild = null;

// Any answer on the bridge port means a bridge is already running.
function bridgeIsUp() {
  return new Promise((resolve) => {
    const request = http.get(
      { host: "127.0.0.1", port: BRIDGE_PORT, path: "/", timeout: 1500 },
      (response) => {
        response.resume();
        resolve(true);
      },
    );

    request.on("error", () => resolve(false));

    request.on("timeout", () => {
      request.destroy();
      resolve(false);
    });
  });
}

function startWhatsappBridge() {
  const log = fs.openSync(BRIDGE_LOG, "a");

  bridgeChild = spawn("cmd.exe", ["/d", "/s", "/c", "node bridge.mjs"], {
    cwd: BRIDGE_DIR,
    windowsHide: true,
    stdio: ["ignore", log, log],
  });

  bridgeChild.on("exit", () => {
    bridgeChild = null;
  });

  bridgeChild.on("error", () => {
    bridgeChild = null;
  });
}

function stopBridgeOnQuit() {
  if (bridgeChild && bridgeChild.pid) {
    spawn("taskkill", ["/PID", String(bridgeChild.pid), "/T", "/F"], {
      windowsHide: true,
    });
  }
}

app.on("will-quit", stopBridgeOnQuit);

// =====================================================
// ELECTRON STARTUP
// =====================================================

if (hasLock) {
  app.whenReady().then(() => {
    createWindow();

    // Start the NEXA backend if nothing is answering on its port yet.
    backendIsUp().then((up) => {
      if (!up) startBackend();
    });

    // Start the WhatsApp bridge too, so new messages are saved while NEXA runs.
    bridgeIsUp().then((up) => {
      if (!up) startWhatsappBridge();
    });

    // -------------------------------------
    // KEYBOARD SHORTCUTS
    // -------------------------------------

    const registered = globalShortcut.register("Super+Alt+S", toggleWindow);

    const fallback = globalShortcut.register("Control+Alt+S", toggleWindow);

    if (registered) {
      console.log("NEXA shortcut registered: Win+Alt+S");
    }

    if (fallback) {
      console.log("NEXA fallback shortcut: Ctrl+Alt+S");
    }

    if (!registered && !fallback) {
      showWindow();

      dialog.showErrorBox(
        "NEXA shortcuts unavailable",
        "Close the old NEXA shortcut listener and restart NEXA.",
      );
    }

    // -------------------------------------
    // START VOICE
    // -------------------------------------

    // -------------------------------------
    // BACKEND RESTART (Refresh Backend button)
    // -------------------------------------

    ipcMain.handle("nexa:backend-restart", () => {
      return restartBackend();
    });

    // -------------------------------------
    // START VOICE
    // -------------------------------------

    ipcMain.handle("nexa:start", () => {
      return startVoice();
    });

    // -------------------------------------
    // STOP VOICE
    // -------------------------------------

    ipcMain.handle("nexa:stop", () => {
      return stopVoice();
    });

    // -------------------------------------
    // CHAT
    // -------------------------------------

    ipcMain.handle("nexa:send", (_event, message) => {
      return sendMessage(message);
    });

    // -------------------------------------
    // MUTE
    // -------------------------------------

    ipcMain.handle("nexa:mute", (_event, value) => {
      return setMute(Boolean(value));
    });

    // -------------------------------------
    // WINDOW CONTROLS
    // -------------------------------------

    ipcMain.handle("nexa:window", (_event, action) => {
      if (action === "hide") {
        hideWindow();
      }

      if (action === "show") {
        showWindow();

        startVoice();
      }

      if (action === "minimize" && mainWindow && !mainWindow.isDestroyed()) {
        if (!backgroundListen) stopVoice();

        mainWindow.minimize();
      }

      if (action === "quit") {
        app.quit();
      }

      return {
        ok: true,
      };
    });

    // -------------------------------------
    // APPROVED WEBSITES
    // -------------------------------------

    const sites = Object.freeze({
      youtube: "https://www.youtube.com",

      whatsapp: "https://web.whatsapp.com",

      instagram: "https://www.instagram.com",

      gmail: "https://mail.google.com",

      github: "https://github.com",
    });

    // -------------------------------------
    // OPEN WEBSITE
    // -------------------------------------

    ipcMain.handle("nexa:website", async (_event, name) => {
      const url = sites[String(name || "").toLowerCase()];

      if (!url) {
        return {
          ok: false,
          error: "Unknown website.",
        };
      }

      try {
        await shell.openExternal(url);

        return {
          ok: true,
        };
      } catch (error) {
        return {
          ok: false,
          error: error.message,
        };
      }
    });
  });
}

// =====================================================
// CLEANUP
// =====================================================

app.on("will-quit", () => {
  globalShortcut.unregisterAll();

  stopVoice();
});

app.on("window-all-closed", () => {
  app.quit();
});
