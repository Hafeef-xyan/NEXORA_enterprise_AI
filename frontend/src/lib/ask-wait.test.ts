import { act, renderHook, waitFor as settle } from "@testing-library/react";

import { clearWait, useAskWait, waitFor } from "./ask-wait";

const KEY = "nexora.ask-wait-until";

afterEach(() => clearWait());

describe("the shared wait after a rate limit", () => {
  it("counts down from the server's Retry-After and is stored for other tabs", async () => {
    const { result } = renderHook(() => useAskWait());
    expect(result.current).toBe(0);

    act(() => waitFor(30));

    // The page clock catches up just after the wait starts.
    await settle(() => expect(result.current).toBe(30));
    expect(Number(window.localStorage.getItem(KEY))).toBeGreaterThan(Date.now());
  });

  it("starts when another tab is told to wait", async () => {
    const { result } = renderHook(() => useAskWait());
    const until = Date.now() + 12_000;

    act(() => {
      window.localStorage.setItem(KEY, String(until));
      window.dispatchEvent(new StorageEvent("storage", { key: KEY }));
    });

    // The page clock catches up just after the wait starts.
    await settle(() => expect(result.current).toBe(12));
  });

  it("keeps the longer wait when a shorter one arrives", async () => {
    const { result } = renderHook(() => useAskWait());

    act(() => {
      waitFor(40);
      waitFor(5);
    });

    // The page clock catches up just after the wait starts.
    await settle(() => expect(result.current).toBe(40));
  });
});
