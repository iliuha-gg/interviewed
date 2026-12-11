import { LazyMotion } from "motion/react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { cache } from "./api/client";
import App from "./app/App";
import AuthGate from "./app/AuthGate";
import { announceReady } from "./platform/telegram";
import "./styles/tailwind.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/app.css";
const loadFeatures = () =>
  import("./app/motionFeatures").then((m) => m.default);
history.scrollRestoration = "manual";
announceReady();
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <LazyMotion features={loadFeatures} strict>
        <AuthGate>
          <App />
        </AuthGate>
      </LazyMotion>
    </BrowserRouter>
  </QueryClientProvider>,
);
