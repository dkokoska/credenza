import React from "react";
import ReactDOM from "react-dom/client";
import { AlphaStandaloneApp } from "./AlphaStandaloneApp";
import "./index.css";

document.documentElement.setAttribute("data-surface", "alpha");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AlphaStandaloneApp />
  </React.StrictMode>
);
