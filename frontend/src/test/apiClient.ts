import createClient from "openapi-fetch";

import type { paths } from "../api/schema";

type ClientModule = typeof import("../api/client");

/**
 * For the factory of `vi.mock("…/api/client")`: jsdom cannot build a `Request`
 * from the relative URL the real client uses.
 */
export async function withAbsoluteApi(
  importOriginal: () => Promise<ClientModule>,
): Promise<ClientModule> {
  const actual = await importOriginal();
  return {
    ...actual,
    api: createClient<paths>({
      baseUrl: "http://localhost",
      fetch: (request) => globalThis.fetch(request),
    }),
  };
}
