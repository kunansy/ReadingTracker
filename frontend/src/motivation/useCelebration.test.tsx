// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { Toaster, ToasterProvider } from "../motion/Toaster";
import { systemKeys } from "../system/queries";
import { requestsTo, stubApi } from "../test/api";
import { achievements, overview } from "./testData";
import { type CelebrationEnvironment, useCelebration } from "./useCelebration";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const OVERVIEW_PATH = "/api/v1/system/analytics/overview";
const AWARD_PATH = "/api/v1/system/achievements/award";
const CENTER = { x: 500, y: 400 };

function setup(after: { status?: number; body?: unknown }) {
  const fetchMock = stubApi({
    [OVERVIEW_PATH]: after,
    [`POST ${AWARD_PATH}`]: { body: achievements() },
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const burst = vi.fn();
  const env: CelebrationEnvironment = { burst, viewportCenter: () => CENTER };
  const { result } = renderHook(() => useCelebration(env), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        <ToasterProvider>
          {children}
          <Toaster />
        </ToasterProvider>
      </QueryClientProvider>
    ),
  });
  return { celebrate: result.current, queryClient, burst, fetchMock };
}

function toastLines(): (string | null)[] {
  return [...document.querySelectorAll(".toast p")].map((line) => line.textContent);
}

describe("useCelebration", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("reports what the action changed since the overview before it", async () => {
    const { celebrate, queryClient, burst } = setup({
      body: overview({ pages_today: 35 }),
    });
    queryClient.setQueryData(systemKeys.overview, overview({ pages_today: 10 }));

    await act(() => celebrate("log"));

    expect(toastLines()).toEqual(["+25 pages.", "Daily goal: 35 of 40 pages."]);
    expect(document.querySelector(".toast")?.className).toContain("toast--success");
    expect(burst).toHaveBeenCalledExactlyOnceWith(CENTER, "small");
  });

  test("a big effect is a milestone with a large burst", async () => {
    const { celebrate, queryClient, burst } = setup({ body: overview({ pages_today: 40 }) });
    queryClient.setQueryData(systemKeys.overview, overview({ pages_today: 35 }));

    await act(() => celebrate("log"));

    expect(toastLines()).toEqual(["+5 pages.", "Daily goal reached."]);
    expect(document.querySelector(".toast")?.className).toContain("toast--milestone");
    expect(burst).toHaveBeenCalledExactlyOnceWith(CENTER, "large");
  });

  test("the overview is read again even when it is fresh", async () => {
    const { celebrate, queryClient, fetchMock } = setup({ body: overview({ notes_today: 1 }) });
    queryClient.setQueryData(systemKeys.overview, overview());

    await act(() => celebrate("note"));

    expect(requestsTo(fetchMock, OVERVIEW_PATH)).toHaveLength(1);
    expect(queryClient.getQueryData(systemKeys.overview)).toEqual(overview({ notes_today: 1 }));
  });

  test("the particles start from the element of the action", async () => {
    const { celebrate, burst } = setup({ body: overview() });
    const button = document.createElement("button");
    const rect = { left: 10, top: 20, width: 30, height: 40 } as DOMRect;
    button.getBoundingClientRect = () => rect;

    await act(() => celebrate("card", button));

    expect(burst).toHaveBeenCalledExactlyOnceWith(rect, "small");
  });

  test("the achievements are awarded after the action", async () => {
    const { celebrate, fetchMock } = setup({ body: overview() });

    await act(() => celebrate("note"));

    await waitFor(() => expect(requestsTo(fetchMock, AWARD_PATH)).toHaveLength(1));
  });

  test("an overview that failed to load leaves the plain report", async () => {
    const { celebrate, burst } = setup({ status: 500, body: { detail: "lost" } });

    await act(() => celebrate("complete"));

    expect(toastLines()).toEqual(["Material completed."]);
    expect(burst).toHaveBeenCalledExactlyOnceWith(CENTER, "small");
    expect(screen.getByRole("status").textContent).toContain("Material completed.");
  });
});
