// @vitest-environment jsdom
import { QueryClient, QueryClientProvider, QueryObserver } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { unwrapEmpty } from "../../api/client";
import { noteKeys } from "../../notes/queries";
import { useNoteActions } from "./useNoteActions";

vi.mock("../../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/client")>()),
  api: {
    DELETE: (path: string, init: unknown) => ({ method: "DELETE", path, init }),
    POST: (path: string, init: unknown) => ({ method: "POST", path, init }),
  },
  unwrapEmpty: vi.fn(),
}));

const unwrapMock = vi.mocked(unwrapEmpty);

function setup() {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useNoteActions(), { wrapper });
  return { result, invalidate, qc };
}

beforeEach(() => {
  unwrapMock.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("useNoteActions", () => {
  it.each([
    ["deleteNote", "/api/v1/notes/{note_id}", "DELETE"],
    ["restoreNote", "/api/v1/notes/{note_id}/restore", "POST"],
  ] as const)("%s calls the API and keeps error empty", async (action, path, method) => {
    unwrapMock.mockResolvedValue(undefined);
    const { result } = setup();

    act(() => {
      result.current[action]("n1");
    });

    await waitFor(() => {
      expect(unwrapMock).toHaveBeenCalledWith({
        method,
        path,
        init: { params: { path: { note_id: "n1" } } },
      });
    });
    expect(result.current.error).toBeNull();
  });

  it.each(["deleteNote", "restoreNote"] as const)(
    "%s exposes the API error message",
    async (action) => {
      unwrapMock.mockRejectedValue(new Error("NotFoundError: gone"));
      const { result } = setup();

      act(() => {
        result.current[action]("n1");
      });

      await waitFor(() => {
        expect(result.current.error).toBe("NotFoundError: gone");
      });
    },
  );

  it.each(["deleteNote", "restoreNote"] as const)(
    "%s refreshes the notes list and the analytics even when it fails",
    async (action) => {
      unwrapMock.mockRejectedValue(new Error("boom"));
      const { result, invalidate } = setup();

      act(() => {
        result.current[action]("n1");
      });

      await waitFor(() => {
        expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notes"] });
      });
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ["materials", "analytics"] });
    },
  );

  it("leaves the queries of the deleted note that need it alive for later", async () => {
    unwrapMock.mockResolvedValue(undefined);
    const { result, qc } = setup();
    const keys = {
      note: noteKeys.byId("n1"),
      similar: noteKeys.similar("n1"),
      similarOfOther: noteKeys.similar("n2"),
    };
    const fetches = { note: vi.fn(), similar: vi.fn(), similarOfOther: vi.fn() };
    const unsubscribes = (["note", "similar", "similarOfOther"] as const).map((name) => {
      qc.setQueryData(keys[name], "cached");
      const observer = new QueryObserver(qc, {
        queryKey: keys[name],
        queryFn: () => {
          fetches[name]();
          return "fresh";
        },
        staleTime: Infinity,
      });
      return observer.subscribe(() => {});
    });

    act(() => {
      result.current.deleteNote("n1");
    });

    await waitFor(() => {
      expect(fetches.note).toHaveBeenCalledTimes(1);
    });
    expect(fetches.similarOfOther).toHaveBeenCalledTimes(1);
    expect(fetches.similar).not.toHaveBeenCalled();
    expect(qc.getQueryState(keys.similar)?.isInvalidated).toBe(true);
    for (const unsubscribe of unsubscribes) {
      unsubscribe();
    }
  });

  it("clears the error when a later action succeeds", async () => {
    unwrapMock.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(undefined);
    const { result } = setup();

    act(() => {
      result.current.deleteNote("n1");
    });
    await waitFor(() => {
      expect(result.current.error).toBe("boom");
    });

    act(() => {
      result.current.restoreNote("n1");
    });
    await waitFor(() => {
      expect(result.current.error).toBeNull();
    });
  });

  it("keeps the error visible while a later action is still running", async () => {
    unwrapMock.mockRejectedValueOnce(new Error("boom")).mockReturnValueOnce(new Promise(() => {}));
    const { result } = setup();

    act(() => {
      result.current.deleteNote("n1");
    });
    await waitFor(() => {
      expect(result.current.error).toBe("boom");
    });

    act(() => {
      result.current.restoreNote("n1");
    });
    await waitFor(() => {
      expect(unwrapMock).toHaveBeenCalledTimes(2);
    });
    expect(result.current.error).toBe("boom");
  });

  it("keeps the error of an earlier action that fails after a later success", async () => {
    let rejectDelete: (err: Error) => void = () => {};
    unwrapMock
      .mockReturnValueOnce(
        new Promise((_, reject) => {
          rejectDelete = reject;
        }),
      )
      .mockResolvedValueOnce(undefined);
    const { result } = setup();

    act(() => {
      result.current.deleteNote("n1");
    });
    act(() => {
      result.current.restoreNote("n2");
    });
    await waitFor(() => {
      expect(unwrapMock).toHaveBeenCalledTimes(2);
    });

    act(() => {
      rejectDelete(new Error("delete failed"));
    });
    await waitFor(() => {
      expect(result.current.error).toBe("delete failed");
    });
  });

  it("dismissError clears the error", async () => {
    unwrapMock.mockRejectedValueOnce(new Error("boom"));
    const { result } = setup();

    act(() => {
      result.current.deleteNote("n1");
    });
    await waitFor(() => {
      expect(result.current.error).toBe("boom");
    });

    act(() => {
      result.current.dismissError();
    });
    expect(result.current.error).toBeNull();
  });
});
