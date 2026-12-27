import { noop, type QueryClient } from "@tanstack/react-query";
import { matchPath } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { authKeys } from "./auth/queries";
import { createQueryClient } from "./auth/queryClient";
import {
  type WarmUp,
  warmCompletedMaterial,
  warmLoader,
  warmMaterialUpdate,
  warmNote,
  warmNoteUpdate,
  warmQueue,
} from "./loaders";
import { stubApi } from "./test/api";

vi.mock("./api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("./test/apiClient");
  return withAbsoluteApi(importOriginal);
});

const ME = "/api/v1/auth/me";
const QUEUE = "/api/v1/materials/queue";
const SESSION = { username: "reader" };
const EMPTY_PAGE = { items: [], next_token: null, total_count: 0 };

function load(queryClient: QueryClient, warmUp: WarmUp, pattern: string, address: string): unknown {
  const url = new URL(address, "http://localhost");
  const params = matchPath(pattern, url.pathname)?.params ?? {};
  return warmLoader(
    queryClient,
    warmUp,
  )({ request: new Request(url), url, params, pattern, context: undefined });
}

function sentPaths(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls.map(([request]) => new URL(request.url).pathname);
}

/** Lets every answered request and what follows it run. */
function settle(): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve);
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("warmLoader", () => {
  it("lets the navigation go on while the requests are still in flight", async () => {
    const fetchMock = stubApi({ [ME]: { body: SESSION }, [QUEUE]: () => new Promise(noop) });

    expect(load(createQueryClient(), warmQueue, "/materials/queue", "/materials/queue")).toBeNull();

    await settle();
    expect(sentPaths(fetchMock)).toEqual([ME, QUEUE]);
  });

  it("asks for nothing but the session of an anonymous visitor", async () => {
    const fetchMock = stubApi({ [ME]: { status: 401, body: { detail: "Not authenticated" } } });

    load(createQueryClient(), warmQueue, "/materials/queue", "/materials/queue");

    await settle();
    expect(sentPaths(fetchMock)).toEqual([ME]);
  });

  it("ends the session when the API answers 401", async () => {
    stubApi({ [QUEUE]: { status: 401, body: { detail: "Not authenticated" } } });
    const queryClient = createQueryClient();
    queryClient.setQueryData(authKeys.session, SESSION);

    load(queryClient, warmQueue, "/materials/queue", "/materials/queue");

    await settle();
    expect(queryClient.getQueryData(authKeys.session)).toBeNull();
  });

  it("does not repeat a request whose answer is fresh", async () => {
    const fetchMock = stubApi({ [QUEUE]: { body: EMPTY_PAGE } });
    const queryClient = createQueryClient();
    queryClient.setQueryData(authKeys.session, SESSION);

    load(queryClient, warmQueue, "/materials/queue", "/materials/queue?title_query=sicp");
    await settle();
    load(queryClient, warmQueue, "/materials/queue", "/materials/queue?title_query=sicp");
    await settle();

    expect(sentPaths(fetchMock)).toEqual([QUEUE]);
  });

  it.each([
    [
      "a completed material",
      warmCompletedMaterial,
      "/materials/completed/:materialId",
      "/materials/completed/42",
    ],
    ["a material to update", warmMaterialUpdate, "/materials/update", "/materials/update"],
    ["a note", warmNote, "/notes/:noteId", "/notes/42"],
    ["a note to update", warmNoteUpdate, "/notes/:noteId/update", "/notes/42/update"],
  ])("sends no request for %s without a valid id", async (_page, warmUp, pattern, address) => {
    const fetchMock = stubApi({});
    const queryClient = createQueryClient();
    queryClient.setQueryData(authKeys.session, SESSION);

    load(queryClient, warmUp, pattern, address);

    await settle();
    expect(sentPaths(fetchMock)).toEqual([]);
  });
});
