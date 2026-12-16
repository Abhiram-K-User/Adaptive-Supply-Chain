import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import App from "./App.tsx";
import "./index.css";

// The earlier dark theme stored its choice here; clear it so nothing re-applies it.
localStorage.removeItem("asci_theme_mode");
document.documentElement.classList.remove("dark");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
