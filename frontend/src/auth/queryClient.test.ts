import { describe, expect, it } from "vitest";

import { ApiError } from "../api/client";
import { systemKeys } from "../system/queries";
import { createQueryClient, keepsOverview } from "./queryClient";

function shouldRetry(failureCount: number, error: Error): boolean {
  const retry = createQueryClient().getDefaultOptions().queries?.retry;
  if (typeof retry !== "function") {
    throw new Error("retry is expected to be a function");
  }
  return retry(failureCount, error);
}

describe("query retry policy", () => {
  it.each([400, 401, 403, 404, 409, 422, 501])("does not retry a %i response", (status) => {
    expect(shouldRetry(0, new ApiError("refused", status))).toBe(false);
  });

  it.each([500, 502, 503])("retries a %i response", (status) => {
    expect(shouldRetry(0, new ApiError("failed", status))).toBe(true);
  });

  it("retries a network failure", () => {
    expect(shouldRetry(0, new TypeError("Failed to fetch"))).toBe(true);
  });

  it("gives up after three failures", () => {
    expect(shouldRetry(3, new ApiError("failed", 500))).toBe(false);
  });
});

describe("the numbers of the day", () => {
  it("are stale after any successful change", async () => {
    const queryClient = createQueryClient();
    queryClient.setQueryData(systemKeys.overview, { pages_today: 1 });

    await queryClient
      .getMutationCache()
      .build(queryClient, { mutationFn: () => Promise.resolve(null) })
      .execute(undefined);

    expect(queryClient.getQueryState(systemKeys.overview)?.isInvalidated).toBe(true);
  });

  it("stay fresh after a change that does not move them", async () => {
    const queryClient = createQueryClient();
    queryClient.setQueryData(systemKeys.overview, { pages_today: 1 });

    await queryClient
      .getMutationCache()
      .build(queryClient, { mutationFn: () => Promise.resolve(null), meta: keepsOverview })
      .execute(undefined);

    expect(queryClient.getQueryState(systemKeys.overview)?.isInvalidated).toBe(false);
  });

  it("stay fresh after a failed change", async () => {
    const queryClient = createQueryClient();
    queryClient.setQueryData(systemKeys.overview, { pages_today: 1 });

    await queryClient
      .getMutationCache()
      .build(queryClient, { mutationFn: () => Promise.reject(new ApiError("refused", 409)) })
      .execute(undefined)
      .catch(() => null);

    expect(queryClient.getQueryState(systemKeys.overview)?.isInvalidated).toBe(false);
  });
});
