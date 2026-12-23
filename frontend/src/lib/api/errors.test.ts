import { ApiError, apiErrorFromResponse, isWaitError, parseRetryAfter, toApiError } from "./errors";

function response(status: number, headers: Record<string, string> = {}) {
  return new Response(null, { status, headers });
}

describe("apiErrorFromResponse", () => {
  it("reads the backend's error body", () => {
    const error = apiErrorFromResponse(response(404, { "X-Request-ID": "from-header" }), {
      error: { code: "not_found", message: "Conversation not found.", request_id: "req-1" },
    });

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(404);
    expect(error.code).toBe("not_found");
    expect(error.message).toBe("Conversation not found.");
    expect(error.requestId).toBe("req-1");
  });

  it("maps validation details to form fields", () => {
    const error = apiErrorFromResponse(response(422), {
      error: {
        code: "validation_error",
        message: "The request is invalid.",
        request_id: "req-2",
        details: [
          { field: "body.new_password", message: "Too short" },
          { field: "body.new_password", message: "Second message is ignored" },
          { field: "query.limit", message: "Must be at most 500" },
        ],
      },
    });

    expect(error.fieldErrors).toEqual({ new_password: "Too short", limit: "Must be at most 500" });
  });

  it("tells a busy model from an outage", () => {
    const error = apiErrorFromResponse(response(503, { "Retry-After": "12" }), {
      error: {
        code: "busy",
        message: "NEXORA is answering as many questions as it can.",
        request_id: "r",
      },
    });

    expect(error.code).toBe("busy");
    expect(error.retryAfterSeconds).toBe(12);
    expect(isWaitError(error)).toBe(true);
    expect(isWaitError(apiErrorFromResponse(response(503), null))).toBe(false);
  });

  it("carries Retry-After on rate limits", () => {
    const error = apiErrorFromResponse(response(429, { "Retry-After": "42" }), {
      error: {
        code: "rate_limited",
        message: "Too many failed sign-in attempts.",
        request_id: null,
      },
    });

    expect(error.code).toBe("rate_limited");
    expect(error.retryAfterSeconds).toBe(42);
  });

  it("falls back to the status for bodies not in the API's shape", () => {
    const error = apiErrorFromResponse(
      response(502, { "X-Request-ID": "req-3" }),
      "<html>Bad gateway</html>",
    );

    expect(error.code).toBe("bad_gateway");
    expect(error.message).toBe("NEXORA is temporarily unavailable. Please try again shortly.");
    expect(error.requestId).toBe("req-3");
  });

  it("treats an undocumented status as unknown", () => {
    const error = apiErrorFromResponse(response(418), undefined);
    expect(error.code).toBe("unknown_error");
    expect(error.message).toBe("Something went wrong. Please try again.");
  });
});

describe("parseRetryAfter", () => {
  it("reads seconds and HTTP dates", () => {
    const now = Date.parse("2026-12-13T10:00:00Z");
    expect(parseRetryAfter("30", now)).toBe(30);
    expect(parseRetryAfter("Sun, 13 Dec 2026 10:01:30 GMT", now)).toBe(90);
    expect(parseRetryAfter("Sun, 13 Dec 2026 09:00:00 GMT", now)).toBe(0);
  });

  it("ignores missing or unreadable values", () => {
    expect(parseRetryAfter(null)).toBeNull();
    expect(parseRetryAfter("soon")).toBeNull();
  });
});

describe("toApiError", () => {
  it("treats a failed fetch as a network error", () => {
    const error = toApiError(new TypeError("Failed to fetch"));
    expect(error.status).toBe(0);
    expect(error.code).toBe("network_error");
    expect(error.message).toMatch(/can’t reach nexora/i);
  });

  it("passes ApiErrors through", () => {
    const original = new ApiError({ status: 403, code: "forbidden" });
    expect(toApiError(original)).toBe(original);
  });
});
