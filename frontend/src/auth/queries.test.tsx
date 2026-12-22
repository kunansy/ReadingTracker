// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { overview } from "../motivation/testData";
import { useOverview } from "../system/queries";
import { requestsTo, stubApi } from "../test/api";
import { LogoutButton } from "./LogoutButton";
import { useSession } from "./queries";
import { createQueryClient } from "./queryClient";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const OVERVIEW_PATH = "/api/v1/system/analytics/overview";

function Page() {
  const { data } = useOverview();
  return (
    <>
      {data ? <p>Pages today: {data.pages_today}</p> : null}
      <LogoutButton className="logout" />
    </>
  );
}

function App() {
  const { data: session } = useSession();
  if (session === undefined) {
    return null;
  }
  return session ? <Page /> : <p>Logged out</p>;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("useLogout", () => {
  test("does not ask for the numbers of the day without a session", async () => {
    const fetchMock = stubApi({
      "/api/v1/auth/me": { body: { username: "reader" } },
      "POST /api/v1/auth/logout": { status: 204 },
      [OVERVIEW_PATH]: { body: overview({ pages_today: 7 }) },
    });
    render(
      <QueryClientProvider client={createQueryClient()}>
        <App />
      </QueryClientProvider>,
    );
    await screen.findByText("Pages today: 7");

    fireEvent.click(screen.getByRole("button", { name: "Log out" }));

    await screen.findByText("Logged out");
    expect(requestsTo(fetchMock, OVERVIEW_PATH)).toHaveLength(1);
  });
});
