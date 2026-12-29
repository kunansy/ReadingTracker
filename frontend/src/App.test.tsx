import type { QueryClient } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import { createQueryClient } from "./auth/queryClient";
import { createRoutes } from "./routes";

vi.mock("./api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api/client")>();
  const { default: createClient } = await import("openapi-fetch");
  return {
    ...actual,
    api: createClient<import("./api/schema").paths>({
      baseUrl: "http://localhost",
      fetch: (request) => globalThis.fetch(request),
    }),
  };
});

const ME = "/api/v1/auth/me";
const LOGIN = "/api/v1/auth/login";
const LOGOUT = "/api/v1/auth/logout";
const SESSION = { username: "reader" };
const UNAUTHORIZED = { status: 401, body: { detail: "Not authenticated" } };

type Reply = { status: number; body?: unknown };
type Call = { method: string; path: string; body: unknown };

let calls: Call[];

function stubApi(routes: Record<string, Reply | (() => Reply)>) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const key = `${request.method} ${url.pathname}`;
      const text = await request.text();
      calls.push({
        method: request.method,
        path: url.pathname,
        body: text ? JSON.parse(text) : null,
      });

      const route = routes[key] ?? { status: 404, body: { detail: `unexpected ${key}` } };
      const { status, body } = typeof route === "function" ? route() : route;
      return new Response(body === undefined ? null : JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
}

function callsTo(method: string, path: string): Call[] {
  return calls.filter((call) => call.method === method && call.path === path);
}

let queryClient: QueryClient;
let router: ReturnType<typeof createMemoryRouter>;

function renderAt(path: string) {
  queryClient = createQueryClient();
  router = createMemoryRouter(createRoutes(queryClient), { initialEntries: [path] });
  render(<App queryClient={queryClient} router={router} />);
}

async function expectLocation(expected: string) {
  await waitFor(() => {
    const { pathname, search } = router.state.location;
    expect(`${pathname}${search}`).toBe(expected);
  });
}

async function submitLogin(username: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Username"), { target: { value: username } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
}

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
});

afterEach(() => {
  cleanup();
  router.dispose();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const CARDS_SECTION = {
  "GET /api/v1/cards/": { status: 200, body: { items: [], next_token: null, total_count: 0 } },
  "GET /api/v1/materials/with-cards-titles": { status: 200, body: { items: {} } },
};

describe("App routes", () => {
  it("shows the not found page for an unknown path without asking for a session", () => {
    stubApi({});

    renderAt("/no-such-section/page");

    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("asks once for what the loader and the page both need", async () => {
    stubApi({ [`GET ${ME}`]: { status: 200, body: SESSION }, ...CARDS_SECTION });

    renderAt("/cards?material_id=42");

    expect(await screen.findByText("Total 0 cards found")).toBeTruthy();
    expect(callsTo("GET", ME).length).toBe(1);
    expect(callsTo("GET", "/api/v1/cards/").length).toBe(1);
  });

  it("shows an error instead of an empty screen when a layout fails to render", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    stubApi({
      [`GET ${ME}`]: { status: 200, body: SESSION },
      // An answer without the list the announcer reads: it renders outside the shell.
      "GET /api/v1/system/achievements": { status: 200, body: { unseen: {} } },
    });

    renderAt("/cards");

    expect((await screen.findByText(/This page failed to show/)).textContent).toContain("filter");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("redirects the root path to materials for a logged in user", async () => {
    stubApi({ [`GET ${ME}`]: { status: 200, body: SESSION } });

    renderAt("/");

    await expectLocation("/materials/reading");
  });
});

describe("authentication", () => {
  it("sends an anonymous visitor to the login page and loads no data", async () => {
    stubApi({ [`GET ${ME}`]: UNAUTHORIZED });

    renderAt("/notes?material_id=42");

    await expectLocation("/login");
    expect(await screen.findByRole("button", { name: "Log in" })).toBeTruthy();
    expect(calls.map((call) => call.path)).toEqual([ME]);
  });

  it("shows the section to a logged in user", async () => {
    stubApi({ [`GET ${ME}`]: { status: 200, body: SESSION } });

    renderAt("/cards");

    expect((await screen.findAllByRole("button", { name: "Log out" })).length).toBe(2);
    await expectLocation("/cards");
  });

  it("shows an error instead of the login page when the session check fails", async () => {
    stubApi({ [`GET ${ME}`]: { status: 500, body: { detail: "Database error" } } });

    renderAt("/cards");

    expect((await screen.findByRole("alert")).textContent).toBe("Database error");
    await expectLocation("/cards");
  });

  it("logs in with the typed credentials and returns to the requested page", async () => {
    stubApi({
      [`GET ${ME}`]: UNAUTHORIZED,
      [`POST ${LOGIN}`]: { status: 200, body: SESSION },
    });
    renderAt("/notes?material_id=42");

    await submitLogin("reader", " pass word ");

    await expectLocation("/notes?material_id=42");
    expect(callsTo("POST", LOGIN)).toEqual([
      { method: "POST", path: LOGIN, body: { username: "reader", password: " pass word " } },
    ]);
  });

  it.each(["/system/restore", "/system/backup"])(
    "does not return to %s, which would start its operation",
    async (path) => {
      stubApi({
        [`GET ${ME}`]: UNAUTHORIZED,
        [`POST ${LOGIN}`]: { status: 200, body: SESSION },
      });
      renderAt(path);

      await submitLogin("reader", "password");

      await expectLocation("/materials/reading");
      expect(callsTo("POST", `/api/v1${path}`)).toEqual([]);
    },
  );

  it("keeps the visitor on the login page after a refused login", async () => {
    stubApi({
      [`GET ${ME}`]: UNAUTHORIZED,
      [`POST ${LOGIN}`]: { status: 401, body: { detail: "Invalid username or password" } },
    });
    renderAt("/cards");

    await submitLogin("reader", "wrong");

    expect((await screen.findByRole("alert")).textContent).toBe("Invalid username or password");
    await expectLocation("/login");
  });

  it("opens the home page for a logged in user who visits the login page", async () => {
    stubApi({ [`GET ${ME}`]: { status: 200, body: SESSION } });

    renderAt("/login");

    await expectLocation("/materials/reading");
  });

  it("returns to the login page when the API answers 401 to a logged in user", async () => {
    stubApi({
      [`GET ${ME}`]: { status: 200, body: SESSION },
      "GET /api/v1/cards/": UNAUTHORIZED,
    });

    renderAt("/cards");

    await expectLocation("/login");
    expect(callsTo("GET", "/api/v1/cards/").length).toBe(1);
  });

  it("logs out, forgets the local notes and returns to the login page", async () => {
    let isLoggedIn = true;
    stubApi({
      [`GET ${ME}`]: { status: 200, body: SESSION },
      [`POST ${LOGOUT}`]: () => {
        isLoggedIn = false;
        return { status: 204 };
      },
      "GET /api/v1/cards/": () => (isLoggedIn ? CARDS_SECTION["GET /api/v1/cards/"] : UNAUTHORIZED),
      "GET /api/v1/materials/with-cards-titles": () =>
        isLoggedIn ? CARDS_SECTION["GET /api/v1/materials/with-cards-titles"] : UNAUTHORIZED,
    });
    localStorage.setItem("link-ref-1", "note text");
    localStorage.setItem("add-note-draft", "draft");
    localStorage.setItem("unrelated", "kept");
    renderAt("/cards");

    fireEvent.click((await screen.findAllByRole("button", { name: "Log out" }))[0]!);

    await expectLocation("/login");
    expect(callsTo("POST", LOGOUT).length).toBe(1);
    expect(Object.keys(localStorage)).toEqual(["unrelated"]);
    // The pages still mounted at logout re-create their queries, but those hold no data.
    const withData = queryClient
      .getQueryCache()
      .getAll()
      .filter((query) => query.state.data !== undefined);
    expect(withData.map((query) => query.queryKey)).toEqual([["auth", "session"]]);
  });

  it("stays logged in when the logout request fails", async () => {
    stubApi({
      [`GET ${ME}`]: { status: 200, body: SESSION },
      [`POST ${LOGOUT}`]: { status: 500, body: { detail: "boom" } },
      ...CARDS_SECTION,
    });
    localStorage.setItem("link-ref-1", "note text");
    renderAt("/cards");

    fireEvent.click((await screen.findAllByRole("button", { name: "Log out" }))[0]!);

    expect((await screen.findByRole("alert")).textContent).toBe("boom");
    expect(callsTo("POST", LOGOUT).length).toBe(1);
    await expectLocation("/cards");
    expect(localStorage.getItem("link-ref-1")).toBe("note text");
  });

  it("forgets the data of an expired session at the next login", async () => {
    let isLoggedIn = true;
    stubApi({
      [`GET ${ME}`]: () => (isLoggedIn ? { status: 200, body: SESSION } : UNAUTHORIZED),
      [`POST ${LOGIN}`]: () => {
        isLoggedIn = true;
        return { status: 200, body: SESSION };
      },
      "GET /api/v1/cards/": () => (isLoggedIn ? CARDS_SECTION["GET /api/v1/cards/"] : UNAUTHORIZED),
    });
    localStorage.setItem("link-ref-1", "note text");
    localStorage.setItem("unrelated", "kept");
    renderAt("/cards");
    await waitFor(() => expect(callsTo("GET", "/api/v1/cards/").length).toBe(1));

    isLoggedIn = false;
    await queryClient.refetchQueries({ predicate: (query) => query.queryKey[0] !== "auth" });
    await expectLocation("/login");
    await submitLogin("reader", "password");

    await expectLocation("/cards");
    expect(Object.keys(localStorage)).toEqual(["unrelated"]);
    await waitFor(() => expect(callsTo("GET", "/api/v1/cards/").length).toBe(3));
  });

  it("forgets the data cached before a login", async () => {
    stubApi({
      [`GET ${ME}`]: UNAUTHORIZED,
      [`POST ${LOGIN}`]: { status: 200, body: SESSION },
    });
    localStorage.setItem("link-ref-1", "note text");
    renderAt("/login");
    queryClient.setQueryData(["cards", "stale"], ["previous user"]);

    await submitLogin("reader", "password");

    await expectLocation("/materials/reading");
    expect(queryClient.getQueryData(["cards", "stale"])).toBeUndefined();
    expect(localStorage.getItem("link-ref-1")).toBeNull();
  });
});
