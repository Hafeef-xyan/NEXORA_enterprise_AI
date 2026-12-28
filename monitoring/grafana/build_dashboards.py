"""Generates the NEXORA Grafana dashboards in dashboards/.

The JSON is committed (Grafana loads it from there); this script is its
source. Change a panel here, then regenerate:

    python monitoring/grafana/build_dashboards.py

Monitoring CI fails when the committed JSON differs from this output.
Pass a folder to write somewhere else (CI writes to a temporary one).
"""

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}


class Layout:
    def __init__(self):
        self.x = 0
        self.y = 0
        self.row_h = 0
        self.next_id = 1

    def place(self, w, h):
        if self.x + w > 24:
            self.x = 0
            self.y += self.row_h
            self.row_h = 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w
        self.row_h = max(self.row_h, h)
        return pos

    def newline(self):
        if self.x:
            self.x = 0
            self.y += self.row_h
            self.row_h = 0

    def id(self):
        self.next_id += 1
        return self.next_id - 1


def target(expr, legend="", instant=False, ref="A"):
    t = {"datasource": PROM, "expr": expr, "legendFormat": legend or "__auto", "refId": ref}
    if instant:
        t.update({"instant": True, "range": False, "format": "table"})
    return t


def targets(*pairs):
    return [target(expr, legend, ref=chr(65 + i)) for i, (expr, legend) in enumerate(pairs)]


def row(L, title):
    L.newline()
    pos = {"x": 0, "y": L.y, "w": 24, "h": 1}
    L.y += 1
    return {"type": "row", "id": L.id(), "title": title, "gridPos": pos, "collapsed": False, "panels": []}


def timeseries(L, title, tgts, unit="short", w=12, h=8, desc="", stack=False, minimum=0, maximum=None):
    defaults = {
        "unit": unit,
        "custom": {
            "drawStyle": "line",
            "lineWidth": 2,
            "fillOpacity": 10,
            "showPoints": "never",
            "spanNulls": False,
            "stacking": {"mode": "normal" if stack else "none", "group": "A"},
        },
    }
    if minimum is not None:
        defaults["min"] = minimum
    if maximum is not None:
        defaults["max"] = maximum
    return {
        "type": "timeseries",
        "id": L.id(),
        "title": title,
        "description": desc,
        "datasource": PROM,
        "gridPos": L.place(w, h),
        "targets": tgts,
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }


def stat(L, title, expr, unit="short", w=4, h=4, desc="", thresholds=None, decimals=None, mappings=None, base="green"):
    steps = [{"color": base, "value": None}]
    for value, color in thresholds or []:
        steps.append({"color": color, "value": value})
    defaults = {"unit": unit, "thresholds": {"mode": "absolute", "steps": steps}, "color": {"mode": "thresholds"}}
    if decimals is not None:
        defaults["decimals"] = decimals
    if mappings:
        defaults["mappings"] = mappings
    return {
        "type": "stat",
        "id": L.id(),
        "title": title,
        "description": desc,
        "datasource": PROM,
        "gridPos": L.place(w, h),
        "targets": [target(expr)],
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background",
            "graphMode": "area",
            "textMode": "value",
            "justifyMode": "center",
        },
    }


def table(L, title, expr, w=12, h=8, desc="", mappings=None, organize=None, overrides=None):
    """One instant query, or several (a list of expressions) merged into
    one row per label set."""

    exprs = expr if isinstance(expr, list) else [expr]
    transformations = [{"id": "organize", "options": organize or {}}]
    if len(exprs) > 1:
        transformations.insert(0, {"id": "merge", "options": {}})
    return {
        "type": "table",
        "id": L.id(),
        "title": title,
        "description": desc,
        "datasource": PROM,
        "gridPos": L.place(w, h),
        "targets": [target(e, instant=True, ref=chr(ord("A") + i)) for i, e in enumerate(exprs)],
        "fieldConfig": {"defaults": {"mappings": mappings or []}, "overrides": overrides or []},
        "options": {"showHeader": True, "cellHeight": "sm"},
        "transformations": transformations,
    }


def logs(L, title, expr, w=24, h=10, desc=""):
    return {
        "type": "logs",
        "id": L.id(),
        "title": title,
        "description": desc,
        "datasource": LOKI,
        "gridPos": L.place(w, h),
        "targets": [{"datasource": LOKI, "expr": expr, "refId": "A", "queryType": "range"}],
        "options": {
            "showTime": True,
            "wrapLogMessage": True,
            "sortOrder": "Descending",
            "enableLogDetails": True,
            "prettifyLogMessage": False,
        },
    }


def dashboard(uid, title, description, panels, tags, variables=None, links=True):
    return {
        "uid": uid,
        "title": title,
        "description": description,
        "tags": ["nexora", *tags],
        "timezone": "browser",
        "schemaVersion": 41,
        "version": 1,
        "editable": False,
        "graphTooltip": 1,
        "refresh": "30s",
        "time": {"from": "now-3h", "to": "now"},
        "timepicker": {},
        "templating": {"list": variables or []},
        "annotations": {
            "list": [
                {
                    "builtIn": 1,
                    "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                    "enable": True,
                    "hide": True,
                    "iconColor": "rgba(0, 211, 255, 1)",
                    "name": "Annotations & Alerts",
                    "type": "dashboard",
                }
            ]
        },
        "links": [
            {
                "type": "dashboards",
                "tags": ["nexora"],
                "asDropdown": True,
                "title": "NEXORA dashboards",
                "includeVars": False,
                "keepTime": True,
            }
        ]
        if links
        else [],
        "panels": panels,
    }


def variable(name, label, query, multi=True):
    return {
        "type": "query",
        "name": name,
        "label": label,
        "datasource": PROM,
        "query": {"query": query, "refId": "PrometheusVariableQueryEditor-VariableQuery", "qryType": 1},
        "definition": query,
        "refresh": 2,
        "includeAll": True,
        "multi": multi,
        "allValue": ".*",
        "current": {"selected": True, "text": ["All"], "value": ["$__all"]},
        "sort": 1,
    }


# --------------------------------------------------------------------------
# Service overview
L = Layout()
p = [row(L, "Right now")]
p += [
    stat(L, "Requests/s", "nexora:http_requests:rate5m", "reqps", decimals=2,
         desc="API requests per second over the last 5 minutes."),
    stat(L, "5xx errors", "nexora:http_5xx:ratio_rate5m", "percentunit",
         thresholds=[(0.01, "orange"), (0.05, "red")], desc="Share of API requests answered with a 5xx."),
    stat(L, "Turns (1h)", "sum(increase(nexora_chat_turns_total[1h]))", decimals=0),
    stat(L, "Failed turns", "nexora:chat_turns_failed:ratio_rate15m", "percentunit",
         thresholds=[(0.05, "orange"), (0.2, "red")], desc="Turns that errored or timed out, last 15 minutes."),
    stat(L, "Answer p95", "nexora:chat_turn_duration_seconds:p95_15m", "s",
         thresholds=[(60, "orange"), (120, "red")]),
    stat(L, "Alerts", 'count(ALERTS{alertstate="firing"}) or vector(0)',
         thresholds=[(1, "red")], decimals=0),
]
p.append(row(L, "API"))
p += [
    timeseries(L, "Requests by status", targets(('sum by (status) (rate(nexora_http_requests_total[$__rate_interval]))', "{{status}}")), "reqps", stack=True),
    timeseries(L, "Slowest routes (p95)", targets(("topk(8, route:nexora_http_request_duration_seconds:p95_5m)", "{{route}}")), "s",
               desc="95th percentile per route. Chat, document answers and uploads are left out: they wait for a model or for indexing."),
    timeseries(L, "Requests in progress", targets(("sum(nexora_http_requests_in_progress)", "in progress")), w=8,
               desc="Open answer streams count here for as long as they run."),
    timeseries(L, "Database connections in use", targets(
        ("nexora_db_pool_checked_out_connections", "in use"), ("nexora_db_pool_max_connections", "pool limit")), w=8),
    timeseries(L, "Errors by route", targets(('sum by (route, status) (rate(nexora_http_requests_total{status=~"5.."}[$__rate_interval]))', "{{status}} {{route}}")), "reqps", w=8),
]
p.append(row(L, "Assistant"))
p += [
    timeseries(L, "Chat turns by outcome", targets(("sum by (outcome) (increase(nexora_chat_turns_total[$__rate_interval]))", "{{outcome}}")), stack=True, w=8),
    timeseries(L, "Agent runs", targets(("sum by (agent, status) (increase(nexora_agent_runs_total[$__rate_interval]))", "{{agent}} {{status}}")), stack=True, w=8),
    timeseries(L, "Chat answer time", targets(
        ("histogram_quantile(0.5, sum by (le) (rate(nexora_chat_turn_duration_seconds_bucket[$__rate_interval])))", "p50"),
        ("histogram_quantile(0.95, sum by (le) (rate(nexora_chat_turn_duration_seconds_bucket[$__rate_interval])))", "p95")), "s", w=8),
    timeseries(L, "Tool calls", targets(("topk(10, sum by (tool, outcome) (increase(nexora_tool_calls_total[$__rate_interval])))", "{{tool}} {{outcome}}")), stack=True,
               desc="ERP tools the agents called, by outcome (ok, denied, error)."),
    timeseries(L, "Slowest tools (p95)", targets(("topk(8, histogram_quantile(0.95, sum by (le, tool) (rate(nexora_tool_call_duration_seconds_bucket[$__rate_interval]))))", "{{tool}}")), "s"),
]
p.append(row(L, "Security"))
p += [
    timeseries(L, "Sign-ins", targets(('sum by (status) (increase(nexora_audit_events_total{action="login"}[$__rate_interval]))', "{{status}}")), stack=True, w=8),
    timeseries(L, "Denied requests", targets(('sum by (action) (increase(nexora_audit_events_total{status="denied"}[$__rate_interval]))', "{{action}}")), stack=True, w=8,
               desc="Requests for data outside the user's role or branch."),
    table(L, "Firing alerts", 'ALERTS{alertstate="firing"}', w=8,
          organize={"excludeByName": {"Time": True, "Value": True, "__name__": True, "alertstate": True}}),
]
p.append(row(L, "Logs"))
p.append(logs(L, "API warnings and errors", '{service="api", level=~"WARNING|ERROR|CRITICAL"}',
              desc="Open a line to see its request_id, then search for it to see the whole request."))

overview = dashboard(
    "nexora-overview", "NEXORA · Service overview",
    "Is NEXORA healthy? Traffic, errors, chat turns, agents, tools and security events.",
    p, ["overview"])

# --------------------------------------------------------------------------
# Models (LLMOps)
L = Layout()
sel = 'role=~"$role", provider=~"$provider"'
p = [row(L, "Right now")]
p += [
    stat(L, "Calls/min", f"sum(rate(nexora_llm_requests_total{{{sel}}}[5m])) * 60", decimals=1),
    stat(L, "Model errors", 'max(provider:nexora_llm_errors:ratio_rate10m{provider=~"ollama|groq"}) or vector(0)', "percentunit",
         thresholds=[(0.02, "orange"), (0.1, "red")]),
    stat(L, "Gemini calls (24h)", 'sum(increase(nexora_llm_requests_total{provider="gemini"}[24h])) or vector(0)', decimals=0,
         thresholds=[(1, "orange")], desc="Each one sent a question and ERP data to Google."),
    stat(L, "1st token p95", "nexora:llm_time_to_first_token_seconds:p95_10m", "s", thresholds=[(10, "orange"), (20, "red")]),
    stat(L, "Tokens out/s", f'sum(rate(nexora_llm_tokens_total{{{sel}, kind="output"}}[5m]))', decimals=1),
    stat(L, "Search p95", "nexora:rag_retrieval_duration_seconds:p95_10m", "s", thresholds=[(2, "orange"), (5, "red")]),
]
p.append(row(L, "Capacity"))
p += [
    stat(L, "Running", "max(nexora_model_turns_running)", w=4, decimals=0,
         desc="Chat turns and document questions running the models now."),
    stat(L, "Limit", "max(nexora_model_turns_limit)", w=4, decimals=0,
         desc="MODEL_MAX_CONCURRENT_TURNS: how many may run at once. 0: no limit."),
    stat(L, "Waiting", "max(nexora_model_turns_queued)", w=4, decimals=0,
         thresholds=[(1, "orange"), (8, "red")], desc="Questions waiting for a free model slot."),
    stat(L, "Wait p95", "nexora:model_queue_wait_seconds:p95_10m", "s", w=4,
         thresholds=[(5, "orange"), (15, "red")]),
    stat(L, "Turned away (1h)", 'sum(increase(nexora_model_admissions_total{outcome=~"rejected|timed_out"}[1h])) or vector(0)', w=4, decimals=0,
         thresholds=[(1, "orange"), (20, "red")], desc='Questions answered "NEXORA is busy" (503) with a time to ask again.'),
    stat(L, "Busy share (15m)", "nexora:model_busy:ratio_rate15m", "percentunit", w=4,
         thresholds=[(0.01, "orange"), (0.05, "red")]),
    timeseries(L, "Running, waiting and limit", targets(
        ("max(nexora_model_turns_running)", "running"),
        ("max(nexora_model_turns_queued)", "waiting"),
        ("max(nexora_model_turns_limit)", "limit")), w=12,
        desc="Running stays at or below the limit; the rest wait, up to MODEL_QUEUE_MAX."),
    timeseries(L, "Admissions", targets(("sum by (outcome) (increase(nexora_model_admissions_total[$__rate_interval]))", "{{outcome}}")), stack=True, w=12,
               desc="admitted at once, queued (after waiting), rejected (queue full), timed_out (waited too long). The last two were answered busy."),
]
p.append(row(L, "Calls and latency"))
p += [
    timeseries(L, "Calls by role and outcome", targets((f"sum by (role, outcome) (increase(nexora_llm_requests_total{{{sel}}}[$__rate_interval]))", "{{role}} {{outcome}}")), stack=True),
    timeseries(L, "Call time by role (p95)", targets((f"histogram_quantile(0.95, sum by (le, role) (rate(nexora_llm_request_duration_seconds_bucket{{{sel}}}[$__rate_interval])))", "{{role}}")), "s"),
    timeseries(L, "Time to first token", targets(
        (f"histogram_quantile(0.5, sum by (le) (rate(nexora_llm_time_to_first_token_seconds_bucket{{{sel}}}[$__rate_interval])))", "p50"),
        (f"histogram_quantile(0.95, sum by (le) (rate(nexora_llm_time_to_first_token_seconds_bucket{{{sel}}}[$__rate_interval])))", "p95")), "s",
        desc="How long a user waits before the answer starts to appear."),
    timeseries(L, "Errors by provider", targets(("provider:nexora_llm_errors:ratio_rate10m", "{{provider}}")), "percentunit", maximum=1),
]
p.append(row(L, "Tokens"))
p += [
    timeseries(L, "Tokens / s by role", targets((f"sum by (role, kind) (rate(nexora_llm_tokens_total{{{sel}}}[$__rate_interval]))", "{{role}} {{kind}}")), stack=True),
    timeseries(L, "Tokens per call (average)", targets(
        (f'sum by (role) (rate(nexora_llm_tokens_total{{{sel}, kind="input"}}[$__rate_interval])) / sum by (role) (rate(nexora_llm_requests_total{{{sel}, outcome="ok"}}[$__rate_interval]))', "{{role}} input"),
        (f'sum by (role) (rate(nexora_llm_tokens_total{{{sel}, kind="output"}}[$__rate_interval])) / sum by (role) (rate(nexora_llm_requests_total{{{sel}, outcome="ok"}}[$__rate_interval]))', "{{role}} output")),
        desc="Input growing towards the context window (AGENT_NUM_CTX) means prompts are being cut."),
]
p.append(row(L, "Documents and answers"))
p += [
    timeseries(L, "Document search time", targets(
        ("histogram_quantile(0.5, sum by (le) (rate(nexora_rag_retrieval_duration_seconds_bucket[$__rate_interval])))", "p50"),
        ("histogram_quantile(0.95, sum by (le) (rate(nexora_rag_retrieval_duration_seconds_bucket[$__rate_interval])))", "p95")), "s", w=8),
    timeseries(L, "Chat answer time by strategy (p95)", targets(("histogram_quantile(0.95, sum by (le, strategy) (rate(nexora_chat_turn_duration_seconds_bucket[$__rate_interval])))", "{{strategy}}")), "s", w=8),
    timeseries(L, "Agent failures", targets(('sum by (agent) (increase(nexora_agent_runs_total{status="failed"}[$__rate_interval]))', "{{agent}}")), w=8),
]
p.append(row(L, "Answer quality and versions"))
p += [
    stat(L, "Thumbs down (24h)", "nexora:answer_feedback_down:ratio_1d", "percentunit", w=6,
         thresholds=[(0.15, "orange"), (0.3, "red")],
         desc="Share of today's answer ratings that were not helpful. Each one is a candidate eval case (python -m app.cli.llmops export-feedback)."),
    stat(L, "Ratings (24h)", "sum(increase(nexora_answer_feedback_total[1d])) or vector(0)", w=6, decimals=0),
    stat(L, "Ungrounded (1h)", "nexora:answer_grounding_flagged:ratio_1h", "percentunit", w=6,
         thresholds=[(0.1, "orange"), (0.2, "red")],
         desc="Share of checked answers with a figure or citation the data or documents do not back."),
    stat(L, "Answers checked (1h)", 'sum(increase(nexora_answer_grounding_total{result=~"grounded|flagged"}[1h])) or vector(0)', w=6, decimals=0),
    timeseries(L, "Ratings", targets(("sum by (rating) (increase(nexora_answer_feedback_total[$__rate_interval]))", "{{rating}}")), stack=True, w=8),
    timeseries(L, "Grounding check", targets(("sum by (result) (increase(nexora_answer_grounding_total[$__rate_interval]))", "{{result}}")), stack=True, w=8),
    table(L, "Running versions", "nexora_llm_versions_info", w=8,
          organize={"excludeByName": {"Time": True, "__name__": True, "Value": True, "job": True}},
          desc="The prompt set hash and each role's model@digest. Every answer and trace records the same values; a change here explains a change in quality."),
]
p.append(row(L, "Guardrails and agent behaviour"))
p += [
    stat(L, "Clarifying questions (1h)", "nexora:chat_clarifications:ratio_1h", "percentunit", w=6,
         thresholds=[(0.2, "orange"), (0.3, "red")],
         desc="Share of chat turns the Supervisor answered with a question instead of an answer."),
    stat(L, "Tool loops stopped (1h)", "sum(increase(nexora_tool_loop_stops_total[1h])) or vector(0)", w=6, decimals=0,
         thresholds=[(1, "orange"), (5, "red")],
         desc="Agent tool loops cut off by the safety limits: too many calls, or a tool that keeps failing."),
    stat(L, "Prompt injection flagged (24h)", 'sum(increase(nexora_guardrail_triggers_total{guardrail="prompt_injection"}[1d])) or vector(0)', w=6, decimals=0,
         thresholds=[(1, "orange"), (5, "red")]),
    stat(L, "Answers masked (24h)", 'sum(increase(nexora_guardrail_triggers_total{guardrail="answer_masked"}[1d])) or vector(0)', w=6, decimals=0,
         desc="Answers with personal data the user may not see removed."),
    timeseries(L, "Guardrails", targets(("sum by (guardrail) (increase(nexora_guardrail_triggers_total[$__rate_interval]))", "{{guardrail}}")), stack=True, w=12,
               desc="prompt_injection: flagged question. answer_masked / tool_result_masked: personal data removed. contact_confirmation: answer paused to confirm showing contacts. domain_denied: part of a question needed data the user may not read."),
    timeseries(L, "Tool loops stopped by agent", targets(("sum by (agent) (increase(nexora_tool_loop_stops_total[$__rate_interval]))", "{{agent}}")), stack=True, w=12),
]
p.append(row(L, "Document index"))
p += [
    stat(L, "Last reindex", "nexora_document_index_last_run_success", w=6, base="red", thresholds=[(1, "green")],
         mappings=[{"type": "value", "options": {"0": {"text": "FAILED"}, "1": {"text": "OK"}}}],
         desc="Whether the latest reindex indexed every document."),
    stat(L, "Since last reindex", "time() - nexora_document_index_last_run_timestamp_seconds", "s", w=6, decimals=0),
    stat(L, "Retrieval recall after reindex", "nexora_document_index_retrieval_source_recall", "percentunit", w=6,
         base="red", thresholds=[(0.8, "orange"), (0.9, "green")],
         desc="The retrieval eval run right after the latest reindex, over the questions whose documents are indexed."),
    stat(L, "Chunks on an old embedding model", 'sum(nexora_document_index_chunks{current="false"}) or vector(0)', w=6, decimals=0,
         thresholds=[(1, "red")],
         desc="Search can't match these: reindex (the indexer re-embeds them automatically)."),
    table(L, "Latest reindex: documents", "nexora_document_index_last_run_documents", w=12,
          organize={"excludeByName": {"Time": True, "__name__": True, "job": True, "instance": True}, "renameByName": {"Value": "documents"}}),
    table(L, "Chunks by embedding model", "nexora_document_index_chunks", w=12,
          organize={"excludeByName": {"Time": True, "__name__": True, "job": True, "instance": True}, "renameByName": {"Value": "chunks"}}),
]
models = dashboard(
    "nexora-models", "NEXORA · Models (LLMOps)",
    "Language model calls: latency, time to first token, tokens, errors and cloud fallback, per agent role; answer quality and the running prompt and model versions.",
    p, ["llmops"],
    [variable("role", "Role", "label_values(nexora_llm_requests_total, role)"),
     variable("provider", "Provider", "label_values(nexora_llm_requests_total, provider)")])

# --------------------------------------------------------------------------
# Infrastructure
L = Layout()
svc = 'container_label_com_docker_compose_service!=""'
p = [row(L, "Targets")]
p.append(table(L, "Scrape targets", "up", w=24, h=7,
               mappings=[{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}}}],
               organize={"excludeByName": {"Time": True, "__name__": True}, "renameByName": {"Value": "state"}},
               desc="Every service Prometheus scrapes. gpu is DOWN unless the stack runs with --profile gpu."))
p.append(row(L, "Containers"))
p += [
    timeseries(L, "CPU by service", targets((f"sum by (container_label_com_docker_compose_service) (rate(container_cpu_usage_seconds_total{{{svc}}}[$__rate_interval]))", "{{container_label_com_docker_compose_service}}")), "percentunit", minimum=None,
               desc="1.0 = one full CPU core."),
    timeseries(L, "Memory by service", targets((f"sum by (container_label_com_docker_compose_service) (container_memory_working_set_bytes{{{svc}}})", "{{container_label_com_docker_compose_service}}")), "bytes"),
    timeseries(L, "Network received", targets((f"sum by (container_label_com_docker_compose_service) (rate(container_network_receive_bytes_total{{{svc}}}[$__rate_interval]))", "{{container_label_com_docker_compose_service}}")), "Bps"),
    timeseries(L, "Network sent", targets((f"sum by (container_label_com_docker_compose_service) (rate(container_network_transmit_bytes_total{{{svc}}}[$__rate_interval]))", "{{container_label_com_docker_compose_service}}")), "Bps"),
]
p.append(row(L, "GPU (with --profile gpu)"))
p += [
    timeseries(L, "GPU use", targets(("nvidia_smi_utilization_gpu_ratio", "GPU")), "percentunit", w=8, maximum=1),
    timeseries(L, "GPU memory", targets(("nvidia_smi_memory_used_bytes", "used"), ("nvidia_smi_memory_total_bytes", "total")), "bytes", w=8),
    timeseries(L, "GPU temperature", targets(("nvidia_smi_temperature_gpu", "GPU")), "celsius", w=8, minimum=None),
]
p.append(row(L, "PostgreSQL"))
p += [
    timeseries(L, "Connections", targets(('sum by (datname) (pg_stat_database_numbackends{datname!=""})', "{{datname}}"), ("max(pg_settings_max_connections)", "max_connections")), w=8),
    timeseries(L, "Transactions / s", targets(
        ('sum(rate(pg_stat_database_xact_commit{datname="nexora"}[$__rate_interval]))', "commits"),
        ('sum(rate(pg_stat_database_xact_rollback{datname="nexora"}[$__rate_interval]))', "rollbacks")), w=8),
    timeseries(L, "Cache hit ratio", targets(('sum(rate(pg_stat_database_blks_hit{datname="nexora"}[$__rate_interval])) / (sum(rate(pg_stat_database_blks_hit{datname="nexora"}[$__rate_interval])) + sum(rate(pg_stat_database_blks_read{datname="nexora"}[$__rate_interval])))', "hit ratio")), "percentunit", w=8, maximum=1,
               desc="Below about 0.99 the database reads from disk often: it may need more memory."),
    timeseries(L, "Database size", targets(('pg_database_size_bytes{datname="nexora"}', "nexora")), "bytes", w=8, minimum=None),
]
p.append(row(L, "Redis and web server"))
p += [
    timeseries(L, "Redis memory", targets(("redis_memory_used_bytes", "used")), "bytes", w=8),
    timeseries(L, "Redis commands / s", targets(("sum(rate(redis_commands_processed_total[$__rate_interval]))", "commands")), w=8),
    timeseries(L, "nginx connections", targets(("nginx_connections_active", "active"), ("nginx_connections_waiting", "waiting")), w=8),
]
ok_mapping = [{"type": "value", "options": {"0": {"text": "OK", "color": "green"}, "1": {"text": "FAILED", "color": "red"}}}]
last_failed = 'max(nexora_maintenance_last_failure_timestamp_seconds{{task="{job}"}} > bool nexora_maintenance_last_success_timestamp_seconds{{task="{job}"}})'
p.append(row(L, "Backups and retention"))
p += [
    stat(L, "Last backup", 'time() - max(nexora_maintenance_last_success_timestamp_seconds{task="backup"} > 0)', "s", w=4, decimals=0,
         thresholds=[(26 * 3600, "red")], desc="Since the last good backup. Taken every BACKUP_INTERVAL_HOURS."),
    stat(L, "Backup", last_failed.format(job="backup"), w=4, mappings=ok_mapping, desc="The last backup attempt."),
    stat(L, "Last restore drill", 'time() - max(nexora_maintenance_last_success_timestamp_seconds{task="restore_drill"} > 0)', "s", w=4, decimals=0,
         thresholds=[(8 * 86400, "red")], desc="Since a backup was last restored into a scratch database and checked table by table."),
    stat(L, "Restore drill", last_failed.format(job="restore_drill"), w=4, mappings=ok_mapping),
    stat(L, "Database backup", 'max(nexora_backup_size_bytes{part="database"})', "bytes", w=4),
    stat(L, "Backups kept", "max(nexora_backups_kept)", w=4, decimals=0, base="red", thresholds=[(1, "green")]),
    timeseries(L, "Records deleted by the retention cleanup", targets(
        ("sum by (kind) (increase(nexora_retention_deleted_total[1d]))", "{{kind}}")), w=16, stack=True,
        desc="Per day, by kind. Retention periods are the *_RETENTION_DAYS settings."),
    stat(L, "Cleanup", last_failed.format(job="cleanup"), w=8, h=8, mappings=ok_mapping, desc="The last retention cleanup."),
]
p.append(row(L, "Logs"))
p.append(logs(L, "Errors from every service",
              '{service=~".+"} |~ `level=(error|crit)|\\[(error|crit|alert|emerg)\\]|\\b(ERROR|CRITICAL|FATAL|PANIC)\\b|Traceback`',
              desc="Error-level lines in each service's own format (JSON, logfmt, nginx, PostgreSQL)."))
infra = dashboard(
    "nexora-infrastructure", "NEXORA · Infrastructure",
    "Containers, GPU, PostgreSQL, Redis, nginx, backups, and errors from every service's logs.",
    p, ["infrastructure"])

# --------------------------------------------------------------------------
# Load test (loadtest/README.md): k6 runs, each tagged with a testid, next
# to what the API and the GPU did meanwhile.
L = Layout()
run = 'testid=~"$testid"'
turn_ms = f"k6_chat_turn_seconds_milliseconds{{{run}}}"
p = [row(L, "Capacity: one row per run")]
p.append(table(L, "Users at once and answer time", [
    # k6 counts from the start of each run, so a run's last value is
    # its total (exact, unlike increase()).
    f"max by (testid) (max_over_time(k6_vus{{{run}}}[$__range]))",
    f"histogram_quantile(0.5, sum by (testid) (last_over_time({turn_ms}[$__range]))) / 1000",
    f"histogram_quantile(0.95, sum by (testid) (last_over_time({turn_ms}[$__range]))) / 1000",
    f"sum by (testid) (histogram_count(last_over_time({turn_ms}[$__range])))",
    f"sum by (testid) (last_over_time(k6_chat_busy_total{{{run}}}[$__range]))",
    f"sum by (testid) (last_over_time(k6_chat_failed_total{{{run}}}[$__range]))",
], w=24, h=11,
    organize={"excludeByName": {"Time": True},
              "renameByName": {"Value #A": "users at once", "Value #B": "p50 (s)", "Value #C": "p95 (s)",
                               "Value #D": "answered", "Value #E": "busy (503)", "Value #F": "failed"}},
    overrides=[{"matcher": {"id": "byRegexp", "options": "p(50|95).*"},
                "properties": [{"id": "unit", "value": "s"}, {"id": "decimals", "value": 1}]},
               {"matcher": {"id": "byRegexp", "options": "users|answered|busy|failed"},
                "properties": [{"id": "decimals", "value": 0}]}],
    desc="Each k6 run (testid) in the time range: the most virtual users at once, and how long a whole answer took them, from question to complete answer, queue wait included. Run one load level per testid: this is the capacity figure, N users at once, X seconds at the 95th percentile."))
p.append(row(L, "During the run"))
p += [
    timeseries(L, "Virtual users", targets((f"sum by (testid) (k6_vus{{{run}}})", "{{testid}}")), w=8),
    timeseries(L, "Answer time", targets(
        (f"histogram_quantile(0.5, sum by (testid) (rate({turn_ms}[$__rate_interval]))) / 1000", "p50 {{testid}}"),
        (f"histogram_quantile(0.95, sum by (testid) (rate({turn_ms}[$__rate_interval]))) / 1000", "p95 {{testid}}")), "s", w=8),
    timeseries(L, "Answers and refusals / min", targets(
        (f"sum by (testid) (histogram_count(rate({turn_ms}[$__rate_interval]))) * 60", "answered {{testid}}"),
        (f"sum by (testid) (rate(k6_chat_busy_total{{{run}}}[$__rate_interval])) * 60", "busy {{testid}}"),
        (f"sum by (testid) (rate(k6_chat_failed_total{{{run}}}[$__rate_interval])) * 60", "failed {{testid}}")), w=8),
]
p.append(row(L, "What the server did"))
p += [
    timeseries(L, "Model slots", targets(
        ("max(nexora_model_turns_running)", "running"),
        ("max(nexora_model_turns_queued)", "waiting"),
        ("max(nexora_model_turns_limit)", "limit")), w=8),
    timeseries(L, "Wait for a slot (p95)", targets(
        ("histogram_quantile(0.95, sum by (le) (rate(nexora_model_queue_wait_seconds_bucket[$__rate_interval])))", "p95")), "s", w=8),
    timeseries(L, "Model call time by role (p95)", targets(
        ("histogram_quantile(0.95, sum by (le, role) (rate(nexora_llm_request_duration_seconds_bucket[$__rate_interval])))", "{{role}}")), "s", w=8),
    timeseries(L, "GPU use", targets(("nvidia_smi_utilization_gpu_ratio", "GPU")), "percentunit", w=8, maximum=1,
               desc="With --profile gpu. Near 100% with answers slowing down: the GPU is the limit."),
    timeseries(L, "GPU memory", targets(("nvidia_smi_memory_used_bytes", "used"), ("nvidia_smi_memory_total_bytes", "total")), "bytes", w=8),
    timeseries(L, "API CPU", targets(('sum(rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_service="api"}[$__rate_interval]))', "api")), "percentunit", w=8, minimum=None,
               desc="1.0 = one full CPU core. Document questions rank passages on the CPU."),
]
loadtest = dashboard(
    "nexora-loadtest", "NEXORA · Load test",
    "k6 load test runs (loadtest/README.md): users at once against answer time, and what the API, the model slots and the GPU did meanwhile.",
    p, ["loadtest"],
    [variable("testid", "Run", "label_values(k6_vus, testid)")])
loadtest["time"] = {"from": "now-6h", "to": "now"}

for name, board in {"nexora-overview": overview, "nexora-models": models, "nexora-infrastructure": infra, "nexora-loadtest": loadtest}.items():
    with (OUT / f"{name}.json").open("w", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(board, indent=2, ensure_ascii=False) + "\n")
    print(name, len(board["panels"]), "panels")
