import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

export interface Reply {
  status?: number;
  body?: unknown;
}

class NoopResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

type Route = Reply | ((request: Request) => Reply);

/**
 * Stubs `fetch` with replies keyed by `"METHOD /path"`, or by the path for a GET.
 * A request without a route is answered with 500, so a test cannot pass on a missing stub.
 */
export function stubApi(routes: Record<string, Route>) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    const route = routes[`${request.method} ${path}`] ?? routes[path];
    const { status = 200, body }: Reply =
      route === undefined
        ? { status: 500, body: { detail: `No stub for ${request.method} ${path}` } }
        : typeof route === "function"
          ? route(request)
          : route;
    return Promise.resolve(
      new Response(body === undefined ? null : JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  // jsdom has none, and the pages observe their own height.
  vi.stubGlobal("ResizeObserver", NoopResizeObserver);
  return fetchMock;
}

/** The requests sent to `path`, as URLs. */
export function requestsTo(fetchMock: ReturnType<typeof stubApi>, path: string): URL[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === path);
}

export function renderAt(page: ReactElement, url: string): QueryClient {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <MemoryRouter initialEntries={[url]}>
      <QueryClientProvider client={queryClient}>{page}</QueryClientProvider>
    </MemoryRouter>,
  );
  return queryClient;
}
