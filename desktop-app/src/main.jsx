import React from "react";
import { createRoot } from "react-dom/client";

import App from "./App.jsx";

import "./styles/global.css";
import "./styles/orb.css";
import "./styles/chat.css";
import "./styles/notifications.css";
import "./styles/futuristic.css";
import "./styles/mockup.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
