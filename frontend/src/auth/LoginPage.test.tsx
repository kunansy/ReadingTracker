// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NOTE_DRAFT_KEY } from "../notes/storage";
import { renderAt, stubApi, type Reply } from "../test/api";
import { LoginPage } from "./LoginPage";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const SESSION_PATH = "/api/v1/auth/me";
const LOGIN = "POST /api/v1/auth/login";
const NOBODY: Reply = { status: 401, body: { detail: "Not authenticated" } };
const SESSION = { username: "reader" };

function renderPage(routes: Record<string, Reply | ((request: Request) => Reply)>) {
  const fetchMock = stubApi(routes);
  renderAt(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<p>Home page</p>} />
    </Routes>,
    "/login",
  );
  return fetchMock;
}

async function submit(username: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Username"), { target: { value: username } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("LoginPage", () => {
  it("sends the credentials and opens the application", async () => {
    const fetchMock = renderPage({ [SESSION_PATH]: NOBODY, [LOGIN]: { body: SESSION } });

    await submit("reader", "correct horse");

    expect(await screen.findByText("Home page")).toBeTruthy();
    const login = fetchMock.mock.calls
      .map(([request]) => request)
      .find((request) => request.method === "POST");
    expect(await login?.json()).toEqual({ username: "reader", password: "correct horse" });
  });

  it("stays on the form and says why the login was refused", async () => {
    renderPage({
      [SESSION_PATH]: NOBODY,
      [LOGIN]: { status: 401, body: { detail: "Invalid username or password" } },
    });

    await submit("reader", "wrong");

    expect((await screen.findByRole("alert")).textContent).toBe("Invalid username or password");
    expect(screen.queryByText("Home page")).toBeNull();
    expect(screen.getByLabelText<HTMLInputElement>("Password").type).toBe("password");
  });

  it("says when there were too many attempts", async () => {
    renderPage({
      [SESSION_PATH]: NOBODY,
      [LOGIN]: { status: 429, body: { detail: "Too many attempts" } },
    });

    await submit("reader", "wrong");

    expect((await screen.findByRole("alert")).textContent).toBe("Too many attempts");
  });

  it("skips the form for somebody already logged in", async () => {
    renderPage({ [SESSION_PATH]: { body: SESSION } });

    expect(await screen.findByText("Home page")).toBeTruthy();
  });

  it("drops the notes draft of the previous user on login", async () => {
    localStorage.setItem(NOTE_DRAFT_KEY, "private text");
    localStorage.setItem("theme", "dark");
    renderPage({ [SESSION_PATH]: NOBODY, [LOGIN]: { body: SESSION } });

    await submit("reader", "correct horse");
    await screen.findByText("Home page");

    expect(localStorage.getItem(NOTE_DRAFT_KEY)).toBeNull();
    expect(localStorage.getItem("theme")).toBe("dark");
  });
});
