import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, type RouterProviderProps } from "react-router-dom";

import { RouterContext } from "./auth/RouterContext";
import { ContextMenuProvider } from "./contexts/ContextMenuContext";
import { MotionSync } from "./motion/MotionSync";
import { Toaster, ToasterProvider } from "./motion/Toaster";
import { ThemeSync } from "./theme/ThemeSync";

interface AppProps {
  /** The client whose cache the loaders of `router` fill. */
  queryClient: QueryClient;
  router: RouterProviderProps["router"];
}

export function App({ queryClient, router }: AppProps) {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeSync />
      <MotionSync />
      <ToasterProvider>
        <ContextMenuProvider>
          <RouterContext value={router}>
            <RouterProvider router={router} />
          </RouterContext>
          <Toaster />
        </ContextMenuProvider>
      </ToasterProvider>
    </QueryClientProvider>
  );
}
