import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router-dom";

import { App } from "./App";
import { createQueryClient } from "./auth/queryClient";
import { createRoutes } from "./routes";

import "./styles/reset.css";
import "./styles/tokens.css";
import "./styles/fonts.css";
import "./styles/style.css";
import "./styles/motion.css";
import "./styles/motivation.css";

const rootEl = document.getElementById("root");
if (!rootEl) {
  throw new Error("root element missing");
}

const queryClient = createQueryClient();
const router = createBrowserRouter(createRoutes(queryClient));

createRoot(rootEl).render(
  <StrictMode>
    <App queryClient={queryClient} router={router} />
  </StrictMode>,
);
