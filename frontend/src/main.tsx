import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { App } from "./App";

import "./styles/tokens.css";
import "./styles/style.css";
import "./styles/motion.css";
import "./styles/motivation.css";
import "./styles/materials/card.css";
import "./styles/materials/reading.css";
import "./styles/materials/analytics.css";
import "./styles/materials/completed.css";
import "./styles/materials/add_material.css";
import "./styles/notes/notes.css";
import "./styles/notes/chapters_nav.css";
import "./styles/notes/add_note.css";
import "./styles/cards/cards_list.css";
import "./styles/cards/add_card.css";
import "./styles/system/system.css";
import "./styles/system/charts.css";
import "./styles/system/analytics.css";
import "./styles/system/achievements.css";

const rootEl = document.getElementById("root");
if (!rootEl) {
  throw new Error("root element missing");
}

createRoot(rootEl).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
