"""Injectable LLM providers.

Any object with `name`, `model` and `complete_json(system, prompt, schema, context)`
can be passed to the planner. Providers must raise `LLMUnavailableError` on any
failure so the planner can fall back to deterministic output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable
from ..schemas.planning import EvidenceRefKind, RiskLevel, StatementType
from ..schemas.common import EvidenceDirection


class LLMUnavailableError(Exception):
    pass


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model: str | None

    def complete_json(self, *, system: str, prompt: str, schema: dict, context: dict) -> dict:
        """Return a JSON object conforming to `schema`. `context` is the structured
        evidence packet already serialized into `prompt`."""


class MockLLMProvider:
    """Deterministic provider for tests and development (no network).

    By default it returns an object matching the requested schema. For a narrative schema
    (`reasoning_summary` + `statements`) it writes a narrative that cites only evidence ids
    present in the packet; for any other schema, a minimal valid instance. Pass `response`
    (dict or callable(context) -> dict) to inject arbitrary output, e.g. hallucinated paths,
    or `fail=True` to simulate an outage.
    """

    name = "mock"
    model = "mock-1"

    def __init__(self, response: dict | Callable[[dict], dict] | None = None, fail: bool = False):
        self.response = response
        self.fail = fail
        self.calls: list[dict] = []

    def complete_json(self, *, system: str, prompt: str, schema: dict, context: dict) -> dict:
        self.calls.append({"system": system, "prompt": prompt, "context": context})
        if self.fail:
            raise LLMUnavailableError("mock provider configured to fail")
        if self.response is not None:
            return self.response(context) if callable(self.response) else self.response
        props = schema.get("properties", {})
        if "reasoning_summary" in props and "statements" in props:
            return self._narrative(context, props)
        return _minimal_instance(schema, schema)

    @staticmethod
    def _narrative(ctx: dict, props: dict) -> dict:
        """A narrative over the evidence packet; only fields the schema has are returned."""
        flag = ctx.get("flag_name", "the flag")
        ev = {e["id"]: e for e in ctx.get("evidence", []) if "id" in e}
        K, D = EvidenceRefKind, EvidenceDirection
        refs = [i for i, e in ev.items() if e.get("kind") == K.CODE_REFERENCE]
        supports = [i for i, e in ev.items() if e.get("kind") == K.STALE_SIGNAL and e.get("direction") == D.SUPPORTS]
        blockers = [i for i, e in ev.items() if e.get("kind") == K.BLOCKER]
        edits = [i for i, e in ev.items() if e.get("kind") == K.PATCH_EDIT]
        statements = []
        if supports:
            statements.append({"type": StatementType.FACT, "text": f"The stale assessment found {len(supports)} supporting signal(s) for '{flag}'.",
                               "evidence_ids": supports[:5]})
        if refs:
            statements.append({"type": StatementType.FACT, "text": f"'{flag}' has {len(refs)} code reference(s) that cleanup must address.",
                               "evidence_ids": refs[:5]})
        if blockers:
            statements.append({"type": StatementType.HYPOTHESIS, "text": "Unresolved blockers mean the flag may still be evaluated in ways the scan cannot see.",
                               "evidence_ids": blockers})
        recommendation = ctx.get("deterministic_recommendation") or (ctx.get("verdict") or {}).get("recommendation")
        if recommendation:
            statements.append({"type": StatementType.RECOMMENDATION, "text": recommendation, "evidence_ids": []})
        facts = "; ".join(f"{k.replace('_', ' ')} is {ctx[k]}" for k in ("stale_status", "recommended_action") if k in ctx)
        out = {"reasoning_summary": f"Mock narrative for '{flag}'" + (f": {facts}." if facts else "."), "statements": statements}
        if "risks" in props:
            out["risks"] = [{"level": RiskLevel.MEDIUM, "description": "Blocker requires human review before cleanup.", "evidence_ids": [b]}
                            for b in blockers]
        if "patch_rationale" in props:
            out["patch_rationale"] = ("The patch keeps the code path that production currently executes and removes the flag check."
                                      if edits else None)
        return out


def _minimal_instance(schema: dict, root: dict):
    """The smallest value valid against a (simple) JSON schema: required properties only."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return _minimal_instance(root.get("$defs", root.get("definitions", {}))[name], root)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            return _minimal_instance(schema[key][0], root)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "default" in schema:
        return schema["default"]
    kind = schema.get("type", "object")
    if isinstance(kind, list):
        kind = kind[0]
    if kind == "object":
        props = schema.get("properties", {})
        return {k: _minimal_instance(props.get(k, {}), root) for k in schema.get("required", [])}
    return {"array": [], "string": "", "integer": 0, "number": 0, "boolean": False, "null": None}.get(kind)


class AnthropicProvider:
    """Claude provider using the official `anthropic` SDK (optional dependency).

    Uses structured outputs (`output_config.format` with a JSON schema) and the
    server-side refusal fallback. Credentials are resolved by the SDK
    (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile).
    """

    name = "anthropic"

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "medium", max_tokens: int = 16000,
                 client: Any | None = None, fallbacks: str | None = "default"):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks
        self._client = client

    def _get_client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depends on environment
                raise LLMUnavailableError("the 'anthropic' package is not installed (pip install anthropic)") from exc
            self._client = anthropic.Anthropic()
        return self._client

    @staticmethod
    def _sdk_errors() -> tuple[type[BaseException], ...]:
        """Exceptions of the SDK (network, auth, rate limit, API status, missing credentials)."""
        try:
            import anthropic
        except ImportError:  # pragma: no cover - an injected client without the SDK installed
            return ()
        return (anthropic.AnthropicError,)

    def complete_json(self, *, system: str, prompt: str, schema: dict, context: dict) -> dict:
        try:
            client = self._get_client()
            kwargs: dict[str, Any] = dict(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            )
            if self.fallbacks:
                response = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks=self.fallbacks, **kwargs)
            else:
                response = client.messages.create(**kwargs)
        except LLMUnavailableError:
            raise
        except self._sdk_errors() as exc:  # network, auth, rate limit, API errors; bugs propagate
            raise LLMUnavailableError(f"{type(exc).__name__}: {exc}") from exc
        if response.stop_reason == "refusal":
            raise LLMUnavailableError("model declined the request (refusal)")
        if response.stop_reason == "max_tokens":
            raise LLMUnavailableError("response truncated at max_tokens")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMUnavailableError("response contained no text block")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMUnavailableError(f"response was not valid JSON: {exc}") from exc


CommandRunner = Callable[[list[str], str, float, str], "subprocess.CompletedProcess[str]"]


def _run(argv: list[str], stdin: str, timeout: float, cwd: str) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, cwd=cwd)


def resolve_claude_executable(executable: str = "claude") -> str | None:
    """Locate the Claude Code CLI. On Windows the npm `claude.cmd` shim is bypassed in
    favour of the native `claude.exe` it forwards to, because cmd.exe re-parses
    arguments and would mangle the JSON schema and system prompt."""
    found = shutil.which(executable)
    if found is None:
        return None
    p = Path(found)
    if p.suffix.lower() in (".cmd", ".bat"):
        native = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if native.is_file():
            return str(native)
        return None  # refuse to pass structured arguments through cmd.exe
    return found


class ClaudeCodeProvider:
    """Runs the Claude Code CLI as a sub-process in headless mode (`claude -p`).

    Uses the signed-in Claude Code account, so no API key is needed. The call is made
    with no tools (`--tools ""`), no MCP servers, no session persistence, the engine's
    own system prompt instead of Claude Code's default, and an empty temporary working
    directory, so the sub-process can only read the evidence packet on stdin and
    return JSON matching `--json-schema`. `--max-budget-usd` caps the spend per call.
    """

    name = "claude-code"

    def __init__(self, model: str | None = None, effort: str | None = None, *, executable: str = "claude",
                 timeout_s: float = 300, max_budget_usd: float = 1.0, runner: CommandRunner | None = None):
        self.model = model
        self.effort = effort
        self.executable = executable
        self.timeout_s = timeout_s
        self.max_budget_usd = max_budget_usd
        self.runner = runner or _run
        self.last_cost_usd: float | None = None
        self.last_session_id: str | None = None

    def build_argv(self, exe: str, system: str, schema: dict) -> list[str]:
        argv = [exe, "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--system-prompt", system,
                "--json-schema", json.dumps(schema, separators=(",", ":")),
                "--max-budget-usd", f"{self.max_budget_usd:g}"]
        if self.model:
            argv += ["--model", self.model]
        if self.effort:
            argv += ["--effort", self.effort]
        return argv

    def complete_json(self, *, system: str, prompt: str, schema: dict, context: dict) -> dict:
        exe = resolve_claude_executable(self.executable)
        if exe is None:
            raise LLMUnavailableError(f"Claude Code CLI '{self.executable}' not found on PATH")
        argv = self.build_argv(exe, system, schema)
        workdir = tempfile.mkdtemp(prefix="flagpilot-claude-")
        try:
            proc = self.runner(argv, prompt, self.timeout_s, workdir)
        except subprocess.TimeoutExpired as exc:
            raise LLMUnavailableError(f"claude CLI timed out after {self.timeout_s}s") from exc
        except OSError as exc:
            raise LLMUnavailableError(f"could not start claude CLI: {exc}") from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        try:
            out = json.loads(proc.stdout)
        except (json.JSONDecodeError, TypeError) as exc:
            detail = (proc.stderr or proc.stdout or "").strip()[:300]
            raise LLMUnavailableError(f"claude CLI exited {proc.returncode} without JSON output: {detail}") from exc
        self.last_cost_usd = out.get("total_cost_usd")
        self.last_session_id = out.get("session_id")
        if out.get("is_error") or proc.returncode != 0:
            raise LLMUnavailableError(f"claude CLI error ({out.get('subtype')}): {str(out.get('result'))[:300]}")
        structured = out.get("structured_output")
        if isinstance(structured, dict):
            return structured
        try:
            parsed = json.loads(out.get("result") or "")
        except json.JSONDecodeError as exc:
            raise LLMUnavailableError("claude CLI returned no structured output") from exc
        if not isinstance(parsed, dict):
            raise LLMUnavailableError("claude CLI result is not a JSON object")
        return parsed


HttpPost = Callable[[str, dict, dict, float], tuple[int, str]]
JSON_MODES = ("auto", "json_schema", "json_object", "none")
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)


def _urllib_post(url: str, headers: dict, body: dict, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def schema_name(schema: dict) -> str:
    """The `json_schema.name` OpenAI-style APIs require: the schema's title (e.g. 'LLMPlanNarrative'),
    restricted to the allowed characters, or 'response' for an untitled schema."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(schema.get("title") or "response"))[:64]


class OpenAICompatibleProvider:
    """Any server implementing OpenAI's Chat Completions API: OpenAI, OpenRouter, Azure
    OpenAI-style gateways, Ollama, vLLM, LM Studio, LiteLLM...

    POSTs to `{base_url}/chat/completions`. `json_mode` controls how JSON is requested:
    'json_schema' (structured outputs; sent with strict=false because the plan schema has
    optional fields), 'json_object' (JSON mode, schema given in the prompt), 'none'
    (schema in the prompt only, for servers that support neither), or 'auto' (the
    provider's choice for the model: json_schema here, per-model for presets like Groq). Uses only the standard
    library; the API key is optional (local servers usually need none) and never appears in
    error messages.
    """

    name = "openai-compatible"

    def __init__(self, model: str, base_url: str, api_key: str | None = None, *, json_mode: str = "auto",
                 timeout_s: float = 120, max_tokens: int | None = None, post: HttpPost | None = None):
        if not model:
            raise ValueError("OpenAI-compatible provider needs a model name (FLAGPILOT_LLM_MODEL)")
        if not base_url or not base_url.startswith(("http://", "https://")):
            raise ValueError("OpenAI-compatible provider needs an http(s) base URL (FLAGPILOT_LLM_BASE_URL)")
        if json_mode not in JSON_MODES:
            raise ValueError(f"FLAGPILOT_LLM_JSON_MODE must be one of {', '.join(JSON_MODES)}")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or None
        self.json_mode = self.resolve_json_mode(json_mode, model)
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.post = post or _urllib_post

    def resolve_json_mode(self, json_mode: str, model: str) -> str:
        """The JSON mode to use for `model` when the configured mode is `json_mode`."""
        return "json_schema" if json_mode == "auto" else json_mode

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def build_request(self, system: str, prompt: str, schema: dict) -> tuple[dict, dict]:
        # An explicit User-Agent: Cloudflare-fronted APIs (Groq) block urllib's default
        # "Python-urllib/x.y" with HTTP 403 (error 1010).
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "flagpilot-lifecycle-engine"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        user = prompt
        if self.json_mode != "json_schema":
            user = (f"{prompt}\n\nRespond with a single JSON object (no prose, no code fences) that matches "
                    f"this JSON Schema:\n{json.dumps(schema)}")
        body: dict[str, Any] = {"model": self.model,
                                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.json_mode == "json_schema":
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": schema_name(schema), "schema": schema, "strict": False}}
        elif self.json_mode == "json_object":
            body["response_format"] = {"type": "json_object"}
        if self.max_tokens:
            body["max_tokens"] = self.max_tokens
        return headers, body

    def complete_json(self, *, system: str, prompt: str, schema: dict, context: dict) -> dict:
        headers, body = self.build_request(system, prompt, schema)
        try:
            status, text = self.post(self.endpoint, headers, body, self.timeout_s)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMUnavailableError(f"could not reach {self.endpoint}: {getattr(exc, 'reason', exc)}") from exc
        if status >= 400:
            raise LLMUnavailableError(f"{self.endpoint} returned HTTP {status}: {self._error_message(text)}")
        try:
            data = json.loads(text)
            choice = data["choices"][0]
            message = choice["message"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailableError("response is not an OpenAI-style chat completion") from exc
        if message.get("refusal"):
            raise LLMUnavailableError(f"model refused: {str(message['refusal'])[:200]}")
        if choice.get("finish_reason") == "length":
            raise LLMUnavailableError("response truncated (finish_reason=length); raise max_tokens")
        content = message.get("content")
        if isinstance(content, list):  # some servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not content:
            raise LLMUnavailableError("response has no message content")
        fenced = _FENCE_RE.match(content)
        try:
            parsed = json.loads(fenced.group(1) if fenced else content)
        except json.JSONDecodeError as exc:
            raise LLMUnavailableError("message content is not valid JSON") from exc
        if not isinstance(parsed, dict):
            raise LLMUnavailableError("message content is not a JSON object")
        return parsed

    @staticmethod
    def _error_message(text: str) -> str:
        try:
            err = json.loads(text).get("error")
            msg = err.get("message") if isinstance(err, dict) else err
        except (json.JSONDecodeError, AttributeError):
            msg = text
        return str(msg)[:300]


GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_DEFAULT_MODEL = "openai/gpt-oss-120b"
# Models documented by Groq as supporting response_format json_schema (checked 2026-11-27,
# console.groq.com/docs/structured-outputs). Every other Groq model gets JSON mode.
GROQ_JSON_SCHEMA_MODELS = frozenset({
    "openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-safeguard-20b",
    "qwen/qwen3.8-27b", "meta-models/muse-spark-open",
})


class GroqProvider(OpenAICompatibleProvider):
    """Groq (console.groq.com) through its OpenAI-compatible API.

    Defaults to `openai/gpt-oss-120b` and Groq's base URL. With json_mode='auto', models
    that support structured outputs get `json_schema`; all others get JSON mode
    (`json_object`, which Groq supports on every model) with the schema in the prompt.
    An API key is required (GROQ_API_KEY).
    """

    name = "groq"

    def __init__(self, model: str | None = None, api_key: str | None = None, *, base_url: str | None = None,
                 json_mode: str = "auto", **kw):
        if not api_key:
            raise ValueError("Groq provider needs an API key (GROQ_API_KEY)")
        super().__init__(model=model or GROQ_DEFAULT_MODEL, base_url=base_url or GROQ_BASE_URL,
                         api_key=api_key, json_mode=json_mode, **kw)

    def resolve_json_mode(self, json_mode: str, model: str) -> str:
        if json_mode != "auto":
            return json_mode
        return "json_schema" if model in GROQ_JSON_SCHEMA_MODELS else "json_object"


PROVIDER_KINDS = ("groq", "openai-compatible", "anthropic", "claude-code", "mock")


def provider_from_config(kind: str, *, model: str | None = None, base_url: str | None = None,
                         api_key: str | None = None, json_mode: str = "auto",
                         max_budget_usd: float | None = None) -> LLMProvider | None:
    """Build the provider named by `kind` (one of PROVIDER_KINDS; empty means no LLM).

    Raises ValueError for an unknown kind or a provider that is missing what it needs
    (an API key, a base URL), so a misconfiguration is never mistaken for "no LLM"."""
    kind = (kind or "").strip().lower()
    model = (model or "").strip() or None
    base_url = (base_url or "").strip() or None
    api_key = (api_key or "").strip() or None
    json_mode = (json_mode or "auto").strip().lower()
    if not kind:
        return None
    if kind == "groq":
        return GroqProvider(model=model, api_key=api_key, base_url=base_url, json_mode=json_mode)
    if kind == "openai-compatible":
        return OpenAICompatibleProvider(model=model or "", base_url=base_url or "", api_key=api_key, json_mode=json_mode)
    if kind == "claude-code":
        return ClaudeCodeProvider(model=model, **({"max_budget_usd": max_budget_usd} if max_budget_usd is not None else {}))
    if kind == "anthropic":
        return AnthropicProvider(**({"model": model} if model else {}))
    if kind == "mock":
        return MockLLMProvider()
    raise ValueError(f"unknown LLM provider '{kind}' (one of: {', '.join(PROVIDER_KINDS)})")


def provider_from_env() -> LLMProvider | None:
    """Build the provider from `FLAGPILOT_LLM_*` environment variables (see provider_from_config).

    groq also accepts GROQ_API_KEY when FLAGPILOT_LLM_API_KEY is unset."""
    env = os.environ.get
    kind = env("FLAGPILOT_LLM_PROVIDER", "")
    budget = env("FLAGPILOT_LLM_MAX_BUDGET_USD")
    return provider_from_config(
        kind, model=env("FLAGPILOT_LLM_MODEL"), base_url=env("FLAGPILOT_LLM_BASE_URL"),
        api_key=env("FLAGPILOT_LLM_API_KEY") or (env("GROQ_API_KEY") if kind.strip().lower() == "groq" else None),
        json_mode=env("FLAGPILOT_LLM_JSON_MODE", "auto"), max_budget_usd=float(budget) if budget else None)
