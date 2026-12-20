const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("nexa", {
  start: () => {
    return ipcRenderer.invoke("nexa:start");
  },

  stop: () => {
    return ipcRenderer.invoke("nexa:stop");
  },

  send: (message) => {
    return ipcRenderer.invoke(
      "nexa:send",
      String(message || "").slice(0, 2000),
    );
  },

  mute: (muted) => {
    return ipcRenderer.invoke("nexa:mute", Boolean(muted));
  },

  window: (action) => {
    return ipcRenderer.invoke("nexa:window", action);
  },

  restartBackend: () => {
    return ipcRenderer.invoke("nexa:backend-restart");
  },

  openSite: (site) => {
    return ipcRenderer.invoke("nexa:website", site);
  },

  onEvent: (callback) => {
    const listener = (_event, payload) => {
      callback(payload);
    };

    ipcRenderer.on("nexa:event", listener);

    return () => {
      ipcRenderer.removeListener("nexa:event", listener);
    };
  },
});
