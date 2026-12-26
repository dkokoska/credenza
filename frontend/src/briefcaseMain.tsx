import React from "react";
import ReactDOM from "react-dom/client";
import { BriefcaseStandaloneApp } from "./BriefcaseStandaloneApp";
import "./index.css";

document.documentElement.setAttribute("data-surface", "briefcase");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BriefcaseStandaloneApp />
  </React.StrictMode>
);
