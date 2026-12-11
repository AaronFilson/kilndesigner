import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { retryRead } from "./api";
import { router } from "./router";
import "./styles.css";
import { applyAppearance, loadAppearance } from "./theme";

applyAppearance(loadAppearance()); // before the first paint, so a dark theme doesn't flash light

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: retryRead } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
