import { api, unwrap } from "./client";
import { ApiError } from "./errors";

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("unwrap", () => {
  it("returns the data of a successful call", async () => {
    const fetchMock = vi.fn(async (_request: Request) =>
      json({ status: "ok", service: "NEXORA", version: "1.0.0" }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const data = await unwrap(api.GET("/api/v1/health"));

    expect(data).toEqual({ status: "ok", service: "NEXORA", version: "1.0.0" });
    const request = fetchMock.mock.calls[0]?.[0];
    expect(request && new URL(request.url).pathname).toBe("/api/v1/health");
  });

  it("throws the API's error as an ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json(
          { error: { code: "unauthorized", message: "Not authenticated.", request_id: "req-9" } },
          401,
        ),
      ),
    );

    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 401, code: "unauthorized", requestId: "req-9" });
  });

  it("turns a network failure into a network_error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );

    await expect(unwrap(api.GET("/api/v1/health"))).rejects.toMatchObject({
      code: "network_error",
      status: 0,
    });
  });

  it("lets a cancelled request stay a cancellation", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new DOMException("The operation was aborted.", "AbortError");
      }),
    );

    await expect(unwrap(api.GET("/api/v1/health"))).rejects.toMatchObject({ name: "AbortError" });
  });
});
