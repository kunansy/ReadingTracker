import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "./ErrorBoundary";

function Broken({ isBroken }: { isBroken: boolean }) {
  if (isBroken) {
    throw new Error("render failed");
  }
  return <p>page content</p>;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ErrorBoundary", () => {
  it("shows its children while they render", () => {
    render(
      <ErrorBoundary resetKey="/a">
        <Broken isBroken={false} />
      </ErrorBoundary>,
    );

    expect(screen.getByText("page content")).toBeTruthy();
  });

  it("replaces a page that failed to render by an error message", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);

    render(
      <ErrorBoundary resetKey="/a">
        <Broken isBroken />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert").textContent).toContain("render failed");
    expect(screen.queryByText("page content")).toBeNull();
  });

  it("shows the given fallback instead of the message of a page", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);

    render(
      <ErrorBoundary resetKey="/a" fallback={<p>no numbers</p>}>
        <Broken isBroken />
      </ErrorBoundary>,
    );

    expect(screen.getByText("no numbers")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the next page after navigation", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { rerender } = render(
      <ErrorBoundary resetKey="/a">
        <Broken isBroken />
      </ErrorBoundary>,
    );

    rerender(
      <ErrorBoundary resetKey="/b">
        <Broken isBroken={false} />
      </ErrorBoundary>,
    );

    expect(screen.getByText("page content")).toBeTruthy();
  });

  it.each([
    ["code", "Failed to fetch dynamically imported module: /assets/NotePage-1.js"],
    ["stylesheet", "Unable to preload CSS for /assets/notes-1.css"],
  ])("reloads the application on retry when the %s of the page did not load", (_part, message) => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const reload = vi.fn();
    const Unloaded = () => {
      throw new Error(message);
    };
    render(
      <ErrorBoundary resetKey="/a" reload={reload}>
        <Unloaded />
      </ErrorBoundary>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("renders the page again on retry", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { rerender } = render(
      <ErrorBoundary resetKey="/a">
        <Broken isBroken />
      </ErrorBoundary>,
    );
    rerender(
      <ErrorBoundary resetKey="/a">
        <Broken isBroken={false} />
      </ErrorBoundary>,
    );
    expect(screen.queryByText("page content")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(screen.getByText("page content")).toBeTruthy();
  });
});
