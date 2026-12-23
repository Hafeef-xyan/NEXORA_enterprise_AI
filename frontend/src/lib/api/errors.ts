/**
 * The API's error model, on the client.
 *
 * Every backend error has one shape (backend/app/api/errors.py):
 *   {"error": {"code", "message", "request_id", "details"?}}
 * code is stable and machine-readable: screens switch on it.
 * message is safe to show to people as is.
 *
 * Responses that are not in that shape (a proxy's 502 page, a network
 * failure) are mapped to the same ApiError, so screens handle one type.
 */

// Mirrors ERROR_CODES in backend/app/api/errors.py.
const STATUS_CODES = {
  400: "bad_request",
  401: "unauthorized",
  403: "forbidden",
  404: "not_found",
  405: "method_not_allowed",
  409: "conflict",
  413: "payload_too_large",
  422: "validation_error",
  429: "rate_limited",
  500: "internal_error",
  502: "bad_gateway",
  503: "service_unavailable",
  504: "timeout",
} as const;

// Codes the backend sends in the body, more specific than the status's.
const BODY_CODES = [
  // 503: every model slot is taken (backend/app/llm/capacity.py); not
  // an outage. Retry-After says when to ask again.
  "busy",
] as const;

export type ApiErrorCode =
  | (typeof STATUS_CODES)[keyof typeof STATUS_CODES]
  | (typeof BODY_CODES)[number]
  // Client-side: the request never got an HTTP response.
  | "network_error"
  // An HTTP status the backend does not document.
  | "unknown_error";

export interface FieldError {
  /** Path as the API reports it, e.g. "body.new_password". */
  field: string;
  message: string;
}

const GENERIC_MESSAGE = "Something went wrong. Please try again.";

// Used only when the response carries no message of its own.
const FALLBACK_MESSAGES: Partial<Record<ApiErrorCode, string>> = {
  network_error: "Can’t reach NEXORA. Check your connection and try again.",
  unauthorized: "Your session has ended. Please sign in again.",
  forbidden: "You don’t have access to this.",
  not_found: "This could not be found.",
  rate_limited: "Too many requests. Please wait a moment and try again.",
  bad_gateway: "NEXORA is temporarily unavailable. Please try again shortly.",
  service_unavailable: "NEXORA is temporarily unavailable. Please try again shortly.",
  busy: "NEXORA is answering as many questions as it can right now. Please try again shortly.",
  timeout: "This took too long. Please try again.",
};

export class ApiError extends Error {
  override readonly name = "ApiError";
  /** HTTP status; 0 when the request never reached the server. */
  readonly status: number;
  readonly code: ApiErrorCode;
  /** Matches the X-Request-ID header and the server logs. */
  readonly requestId: string | null;
  readonly details: FieldError[];
  /** From Retry-After, on 429 and some 503 responses. */
  readonly retryAfterSeconds: number | null;

  constructor(init: {
    status: number;
    code: ApiErrorCode;
    message?: string | null;
    requestId?: string | null;
    details?: FieldError[];
    retryAfterSeconds?: number | null;
    cause?: unknown;
  }) {
    super(init.message || FALLBACK_MESSAGES[init.code] || GENERIC_MESSAGE, { cause: init.cause });
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId ?? null;
    this.details = init.details ?? [];
    this.retryAfterSeconds = init.retryAfterSeconds ?? null;
  }

  /** First message per field, keyed by the field's own name
   * ("body.new_password" -> "new_password"), for forms. */
  get fieldErrors(): Record<string, string> {
    const result: Record<string, string> = {};
    for (const { field, message } of this.details) {
      const name = field.replace(/^(body|query|path|header|cookie)\./, "");
      result[name] ??= message;
    }
    return result;
  }
}

interface ErrorBody {
  error: {
    code: string;
    message: string;
    request_id?: string | null;
    details?: FieldError[];
  };
}

function isErrorBody(value: unknown): value is ErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const error = (value as { error: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

function codeForStatus(status: number): ApiErrorCode {
  return (STATUS_CODES as Record<number, ApiErrorCode>)[status] ?? "unknown_error";
}

function isKnownCode(code: string): code is ApiErrorCode {
  return ([...Object.values(STATUS_CODES), ...BODY_CODES] as string[]).includes(code);
}

/** Refusals that clear by themselves: wait Retry-After, then ask again. */
export function isWaitError(error: ApiError): boolean {
  return error.code === "rate_limited" || error.code === "busy";
}

/** Seconds to wait from a Retry-After header: delta-seconds or an
 * HTTP date. Null when absent or unreadable. */
export function parseRetryAfter(header: string | null, now: number = Date.now()): number | null {
  if (!header) return null;
  const value = header.trim();
  if (/^\d+$/.test(value)) return Number(value);
  const date = Date.parse(value);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.ceil((date - now) / 1000));
}

/** An ApiError from a non-2xx response and its parsed body (JSON, text
 * or nothing). */
export function apiErrorFromResponse(response: Response, body: unknown): ApiError {
  const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
  const headerRequestId = response.headers.get("X-Request-ID");

  if (isErrorBody(body)) {
    const { code, message, request_id, details } = body.error;
    return new ApiError({
      status: response.status,
      code: isKnownCode(code) ? code : codeForStatus(response.status),
      message,
      requestId: request_id ?? headerRequestId,
      details: Array.isArray(details) ? details : [],
      retryAfterSeconds,
    });
  }

  return new ApiError({
    status: response.status,
    code: codeForStatus(response.status),
    requestId: headerRequestId,
    retryAfterSeconds,
  });
}

/** True when a request was cancelled on purpose (AbortController):
 * not an error to show anyone. */
export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/** Any thrown value as an ApiError. A failed fetch (TypeError) means
 * the request never got a response. Check isAbortError first: a
 * cancelled request is not an error to show. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof TypeError) {
    return new ApiError({ status: 0, code: "network_error", cause: error });
  }
  return new ApiError({ status: 0, code: "unknown_error", cause: error });
}
