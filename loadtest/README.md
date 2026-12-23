# Load testing and model capacity

How many people can use NEXORA at once, and how long they wait for an
answer, depends on the GPU and the models. This folder measures it with
[k6](https://grafana.com/docs/k6/), in Docker, in two passes:

1. **Against a fake model** (`fake_ollama.py`): tests the app itself
   (API, agents graph, database, queue) without a GPU.
2. **Against the real model** on the Ollama host: sizes the GPU, and
   gives the figure to set `MODEL_MAX_CONCURRENT_TURNS` from.

Each run is tagged with a name (`LOADTEST_ID`), and the Grafana dashboard
**NEXORA · Load test** shows one row per run: the most users at once and
the 50th and 95th percentile time from question to complete answer.

## How the capacity limit works

All users share the models. At most `MODEL_MAX_CONCURRENT_TURNS` chat
turns and document questions run at once (`backend/app/llm/capacity.py`).
The rest wait in order, up to `MODEL_QUEUE_MAX` of them, for at most
`MODEL_QUEUE_MAX_WAIT_SECONDS`. Past either, the API answers:

```http
HTTP/1.1 503 Service Unavailable
Retry-After: 40

{"error": {"code": "busy", "message": "NEXORA is answering as many questions as it can right now. Please try again shortly.", "request_id": "…"}}
```

`Retry-After` is worked out from how long recent turns took and how many
are waiting. The app shows "NEXORA is busy" with a countdown and keeps
the question. Grafana (**Models (LLMOps)** → **Capacity**) shows running,
waiting and turned-away questions; the alerts `NexoraModelBusy` and
`NexoraModelQueueSlow` fire when it lasts.

The limit is per API process. The stack runs one; with several, divide
the GPU's capacity between them.

## Run it

Everything runs from the repository root, with the stack's monitoring
profile (k6 sends its metrics to Prometheus). The account must be one
that may use the assistant. Its password goes in the environment, never
in a file in the repository.

### 1. Against the fake model

The fake answers like a GPU running `FAKE_PARALLEL` requests at once
(see the top of `fake_ollama.py`). Each user's own limits are raised, so
one test account can act as many users and the shared limit is what is
tested:

```sh
export OLLAMA_BASE_URL=http://fake-ollama:11434 \
       MODEL_MAX_CONCURRENT_TURNS=4 \
       CHAT_MAX_CONCURRENT_PER_USER=1000 CHAT_RATE_LIMIT_PER_MINUTE=100000
docker compose --profile monitoring --profile loadtest up -d --wait

export LOADTEST_USERNAME=… LOADTEST_PASSWORD=…
LOADTEST_ID=fake-ramp LOADTEST_STAGES="1:1m,2:1m,4:1m,8:1m,16:1m,32:1m" \
  docker compose --profile k6 run --rm k6
```

Expect every answer up to the limit, then a queue, then "busy" (503)
replies once the queue is full, and no other failures.

### 2. Against the real model

Start the stack without the fake (unset `OLLAMA_BASE_URL`), with the GPU
metrics, and the limit you want to test:

```sh
unset OLLAMA_BASE_URL
export MODEL_MAX_CONCURRENT_TURNS=1
docker compose --profile monitoring --profile gpu up -d --wait

LOADTEST_ID=gpu-limit1 LOADTEST_STAGES="1:4m,2:4m,4:4m" LOADTEST_THINK_SECONDS=10 \
  docker compose --profile k6 run --rm k6
```

Repeat with a higher `MODEL_MAX_CONCURRENT_TURNS` (and `OLLAMA_NUM_PARALLEL`
to match, below) and compare the rows on the dashboard. Use stages long
enough for several answers each: a real answer takes tens of seconds.

Reset the per-user limits and `OLLAMA_BASE_URL` before using the stack
normally again.

## Ollama settings

These are set on the machine that runs Ollama, as environment variables
for the Ollama server (on Windows: user environment variables, then quit
and restart Ollama from the tray).

| Setting | What | Recommended |
| --- | --- | --- |
| `OLLAMA_NUM_PARALLEL` | Requests one loaded model answers at once. Each one needs its own context memory (about 1.1 GB for qwen3:8b at 8192 tokens). | The largest number that fits in GPU memory next to the model, and the same as `MODEL_MAX_CONCURRENT_TURNS`. |
| `OLLAMA_MAX_LOADED_MODELS` | Models kept in GPU memory at once. | 1 on a GPU with 8 GB or less: every role on the same model. |
| `OLLAMA_KEEP_ALIVE` | How long an idle model stays loaded. The API also sends `OLLAMA_KEEP_ALIVE` (default `30m`) with every call, which wins. | Longer than the quietest gap in a working day. |
| `OLLAMA_FLASH_ATTENTION` | Faster attention, less memory per request. | `1` on NVIDIA GPUs that support it. |
| `OLLAMA_KV_CACHE_TYPE` | How the context memory is stored. `q8_0` halves it (needs flash attention). | `q8_0`: on an 8 GB GPU it is what lets two requests fit next to qwen3:8b. |

Two more things keep the model loaded:

- **One context size per model.** Ollama reloads a model, waiting for
  every call in progress, when it is asked for a different `num_ctx`.
  Document answers on a model the agents also use get `AGENT_NUM_CTX`
  for that reason (`backend/app/llm/factory.py`).
- **One model for every role** on a small GPU. Two models that do not
  both fit in GPU memory are swapped in and out on every switch.

## Measured capacity

On the development machine: one NVIDIA RTX 4070 Laptop GPU (8 GB),
qwen3:8b for every role, `AGENT_NUM_CTX=8192`, Ollama 0.40. Every user
asks one of six questions (ERP figures, stock, a policy from the
documents), waits for the whole answer, pauses 10 s and asks again, for
5 minutes. Time is from question to complete answer, queue wait
included.

| Ollama | `MODEL_MAX_CONCURRENT_TURNS` | Users at once | Answered | Busy | p50 | p95 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 at a time | 1 | 1 | 16 | 0 | 8.4 s | 20.7 s |
| 1 at a time | 1 | 2 | 30 | 0 | 8.1 s | 21.4 s |
| 1 at a time | 1 | 4 | 37 | 0 | 27.3 s | 42.2 s |
| 2 at a time | 2 | 2 | 19 | 0 | 18.4 s | 50.5 s |
| 2 at a time | 2 | 4 | 21 | 4 | 21.3 s | 79 s |
| 2 at a time, flash attention, q8_0 cache | 2 | 2 | 31 | 0 | 7.8 s | 21.6 s |
| 2 at a time, flash attention, q8_0 cache | 2 | 4 | 58 | 0 | 9.1 s | 24.0 s |

The table is k6's own summary. The dashboard's row per run gives the
same figures to within a few percent (its percentiles come from a
histogram).

What it shows:

- **One at a time** (Ollama's default here) holds up to 2 users; at 4
  the GPU is always busy and answers wait their turn (p95 doubles).
- **Two at a time without the memory settings is worse**: the second
  request's context memory pushed 6 of the model's 37 layers off the GPU
  onto the CPU, and every answer slowed down.
- **Two at a time with flash attention and the q8_0 cache** keeps the
  whole model on the GPU (37/37 layers) and answers 4 users almost as
  fast as 1.

So on this GPU: `OLLAMA_NUM_PARALLEL=2`, `OLLAMA_FLASH_ATTENTION=1`,
`OLLAMA_KV_CACHE_TYPE=q8_0` on the Ollama host, and
`MODEL_MAX_CONCURRENT_TURNS=2` (the default).

Measured users ask far more often than real people (a question every
10 s or so after each answer); a person reading the answers and working
with them asks maybe once a minute or two, so the same GPU serves
several times as many people signed in. Measure again on the production
GPU, and after changing models or context sizes.

Against the fake model (4 slots, `MODEL_MAX_CONCURRENT_TURNS=4`), a ramp
from 1 to 32 users answered 215 questions and turned 12 away busy at the
top, once the queue of 16 was full, with no other failures: the API,
the database and the queue are not the limit, the GPU is.
