import { createContext } from "react";
import type { RouterProviderProps } from "react-router-dom";

/** The router itself: `useLocation` keeps the old address until the new page is rendered. */
export const RouterContext = createContext<RouterProviderProps["router"] | null>(null);
