import React from "react";
import ReactDOM from "react-dom/client";
import { BriefcaseStandaloneApp } from "./BriefcaseStandaloneApp";
import { IS_DEMO_MODE } from "./demo/isDemo";
import "./index.css";

document.documentElement.setAttribute("data-surface", "briefcase");

if (!IS_DEMO_MODE && typeof window !== "undefined" && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").catch(() => {
      // non-fatal when running over non-secure origins or dev servers
    });
  });
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BriefcaseStandaloneApp />
  </React.StrictMode>
);
