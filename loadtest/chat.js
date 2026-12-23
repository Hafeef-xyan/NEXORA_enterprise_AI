// Chat load test: virtual users each ask a question, wait for the whole
// answer, pause, and ask again. Run it with Docker (loadtest/README.md):
//
//   docker compose --profile k6 run --rm k6
//
// Settings (environment):
//   BASE_URL        the web app (default http://web:8080, inside the stack)
//   K6_USERNAME     an account that may use the assistant
//   K6_PASSWORD     its password
//   STAGES          users:duration steps, e.g. "1:2m,2:2m,4:2m,8:2m"
//   THINK_SECONDS   pause between a user's questions (default 3)
//   TESTID          a name for this run, a label on every metric
//
// Metrics go to Prometheus (OpenTelemetry) and appear on the
// "NEXORA · Load test" dashboard, next to the API's own metrics.

import exec from "k6/execution";
import http from "k6/http";
import { check, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://web:8080";
const THINK_SECONDS = Number(__ENV.THINK_SECONDS || 3);

// Questions the agents answer from the ERP data and the documents,
// from the routing eval set (backend/evaluation/datasets).
const QUESTIONS = [
  "What was the total revenue of the Kochi branch in January 2017?",
  "What is the total outstanding invoice amount for February 2017?",
  "Show me the top 5 selling products in March 2017.",
  "How many purchase orders were placed in April 2017?",
  "Show the available stock in the Kochi warehouse.",
  "How many days of annual leave do employees get?",
];

function stages() {
  const spec = __ENV.STAGES || "1:1m,2:1m,4:1m";
  return spec.split(",").map((step) => {
    const [target, duration] = step.trim().split(":");
    return { target: Number(target), duration };
  });
}

export const options = {
  scenarios: {
    chat: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: stages(),
      // Let questions already asked finish when the last stage ends.
      gracefulRampDown: "5m",
      gracefulStop: "5m",
    },
  },
  tags: { testid: __ENV.TESTID || "manual" },
  summaryTrendStats: ["avg", "p(50)", "p(95)", "max"],
};

// A whole chat turn, from question to complete answer (real answers only).
const turnSeconds = new Trend("chat_turn_seconds", true);
const answered = new Rate("chat_answered");
const busy = new Counter("chat_busy");
const rateLimited = new Counter("chat_rate_limited");
const failed = new Counter("chat_failed");

let token = null;

function signIn() {
  const response = http.post(
    `${BASE_URL}/api/v1/auth/login`,
    { username: __ENV.K6_USERNAME, password: __ENV.K6_PASSWORD },
    { tags: { name: "login" } },
  );
  if (response.status !== 200) {
    // Without a session every question fails at once: stop the run
    // rather than measure nothing.
    exec.test.abort(`Sign-in failed: HTTP ${response.status}`);
  }
  token = response.json("access_token");
}

export default function () {
  // Each virtual user signs in once, and again when the token expires.
  if (!token) signIn();
  const question = QUESTIONS[(__VU + __ITER) % QUESTIONS.length];

  let response = ask(question);
  if (response.status === 401) {
    signIn();
    response = ask(question);
  }

  // A 200 is not enough: when a model is down the API still answers,
  // with an apology. A real answer here comes from an agent, error-free.
  const ok = check(response, {
    "answered (200)": (r) => r.status === 200,
    "answered by an agent": (r) => r.status === 200 && realAnswer(r),
  });
  const isBusy = response.status === 503 && errorCode(response) === "busy";
  const isLimited = response.status === 429;
  // Every counter gets a value each time, so a run with none shows 0.
  answered.add(ok);
  busy.add(isBusy ? 1 : 0);
  rateLimited.add(isLimited ? 1 : 0);
  failed.add(ok || isBusy || isLimited ? 0 : 1);
  if (ok) {
    turnSeconds.add(response.timings.duration);
  } else if (isBusy || isLimited) {
    // Do as the app does: wait as long as the server asks.
    sleep(Number(response.headers["Retry-After"] || 5));
  }
  sleep(THINK_SECONDS);
}

function ask(question) {
  return http.post(`${BASE_URL}/api/v1/chat`, JSON.stringify({ message: question }), {
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    // A slow answer is a result, not an error.
    timeout: "660s",
    tags: { name: "chat" },
  });
}

function realAnswer(response) {
  try {
    const body = response.json();
    return body.agents.length > 0 && Object.keys(body.errors).length === 0;
  } catch {
    return false;
  }
}

function errorCode(response) {
  try {
    return response.json("error.code");
  } catch {
    return null;
  }
}
