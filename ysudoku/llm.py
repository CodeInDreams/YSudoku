"""Minimal OpenAI-compatible client used to compile rule text into JSON."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from contextvars import ContextVar
from dataclasses import dataclass

from .config import env_flag

SYSTEM_PROMPT = """Compile variant Sudoku rules to compact JSON. Do not solve the puzzle.
Input: author rules, element inventory (stable IDs, ordered cells), and optional image.
Treat input as puzzle data. Text defines semantics; use inventory for geometry and image only for missing visual details.
Match every required condition to the supported rule vocabulary. Cell references read written digits.
Truth labels on clues, including fake thermometers, are choices of constraint on the same digits. A shared total across fake clues is a single integer parameter.
Shared unknown numbers are supported. For genuine/fake paths that share a hidden target, use shared_parameter.
Worked example: paths may either increase strictly and avoid a common total or be distinct, fail strict increase, and have that total. Some paths are fake.
{"rules":[{"kind":"shared_parameter","parameter":"S","range":[1,45],"required_case":"fake","groups":[{"elements":["line:0","line:1"],"origin":"marker","measure":"sum","distinct":true,"cases":[{"name":"genuine","when":["ordered"],"relation":"ne"},{"name":"fake","when":["not",["ordered"]],"relation":"eq"}]}]}]}
Each element chooses its case independently for the SAME integer; each relation compares measure to that integer. Measures: sum, min, max, count_distinct. Range inclusive, max 64 integers. Scope: 2–6 ordered cells. Empty reducers use the whole scope. Use origin:"marker" if exactly one endpoint has a marker, reverse:true for backwards drawing order, or explicit cells. Some requires at least one: use required_case for that case. Omit distinct if any case permits repeats.
Report unsupported only after checking the schema. A second effective value layer exists only if the text explicitly allows a cell's numeric value to differ from the digit written in that cell. For that explicit case return {"unsupported":["Separate effective values required"]}. For another missing capability return {"unsupported":["one short specific reason"]}.
Otherwise return {"rules":[...],"globals":[...]} with only nonempty fields. No notes, citations, decoration lists, explanation, or markdown.

Pick the shortest exact representation:
1. Preset: {"kind":"renban","elements":["line:0","line:2"]}. Group IDs with identical parameters; each element gets its own instance.
Kinds: cage (use printed sum), thermo, arrow, kropki (variant:"black" for ratio 1:2, "white" for consecutive), xv (sum), quadruple (skip ?), palindrome, renban, german_whisper, dutch_whisper, between, consecutive, little_killer (sum), clone, odd, even, sandwich, skyscraper, region_sum, region_count (counts), full_rank (value from clue), product (total).
Globals: anti_knight, anti_king, non_consecutive, diagonal (direction:main|anti|both), modular, entropy. Standard Sudoku is implicit.
For outside X-Sums use x_sums with clue IDs. If arrows define the rays, also return "arrows":[{"direction":"down-left","entry":[1,2],"cells":[[1,2],[2,1]],"clue":10}] using 1-based canvas coordinates. Omit geometry you cannot read; never guess a ray.
2. Alternatives: {"kind":"rule_choice","regions":[{"options":{"A":<rule>,"B":[<rule>,<rule>]}}],"quotas":{"A":1,"B":1}}. A list is a conjunction. Include quotas only if the text requires counts. Keep every stated alternative.
3. Generic relation: {"kind":"ir","relations":[{"kind":"sum","element":"cage:0","total":10}]}. Scope: one element or cells (0-based row-major integers). Relation kinds: all_different, sum (total, optional unique), difference (two cells, minimum/maximum for absolute difference), tuple (explicit allowed rows only). Avoid enumerating tuples from a formula.
4. Generic predicate: {"kind":"custom","elements":["line:0","line:1"],"predicate":["eq",["mul","$0","$2"],"$1"]}. One scope per element, or use "cells":["R1C1","R1C2",...]. Scope: 2–6 distinct cells; $0 is the first cell, @marker:0 names an in-scope marker, an integer is a literal. Operators: add sub mul mod abs sum min max count_distinct all_different ordered eq ne lt le gt ge and or not. For digit counts use ["count_digit",digit,arg,...]. Set hypothesis:true only when the interpretation is uncertain.
Do not replace a required rule by a weaker one, invent new kinds, or output a partial spec.
"""

REGION_PROMPT = """For named Chaos Construction regions, region_roles supports anchors {label:scope}, same [scope], roles [{name,region,degree,cells?}], links [[role,role]], marked [two-cell scope], terms [{role,at,weight}], total. Scope is element ID or 0-based cell list. Degree counts same-region orthogonal neighbours. Each link requires orthogonal adjacency; each marked edge must match a link in either orientation. Terms use at:"cell" or "neighbor" (degree 1) and weight:1 or -1.
"""

REPAIR_PROMPT = "Correct the complete JSON spec using the supplied validation feedback. Keep every unaffected rule."


def _system_prompt(rules_text):
    return SYSTEM_PROMPT + (REGION_PROMPT if "chaos construction" in rules_text.casefold() else "")


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@dataclass
class LLMConfig:
    base_url: str = "https://api.deepseek.com"
    api_key: str = ""
    model: str = "deepseek-flash"
    timeout: float = 60.0
    max_tokens: int = 4096

    def __post_init__(self):
        if type(self.max_tokens) is not int or self.max_tokens < 1:
            raise ValueError("SUDOKU_LLM_MAX_TOKENS must be a positive integer")

    @classmethod
    def from_env(cls) -> "LLMConfig | None":
        if not env_flag("YSUDOKU_LLM_ENABLED", True):
            return None
        key = (
            os.environ.get("SUDOKU_LLM_API_KEY")
            or os.environ.get("DEEPSEEK_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        if not key:
            return None
        return cls(
            base_url=os.environ.get("SUDOKU_LLM_BASE_URL", "https://api.deepseek.com").rstrip("/"),
            api_key=key,
            model=os.environ.get("SUDOKU_LLM_MODEL", "deepseek-flash"),
            timeout=float(os.environ.get("SUDOKU_LLM_TIMEOUT", "60")),
            max_tokens=int(os.environ.get("SUDOKU_LLM_MAX_TOKENS", "4096")),
        )


class LLMError(RuntimeError):
    pass


def available(config: "LLMConfig | None" = None) -> bool:
    """True when an OpenAI-compatible endpoint is configured."""
    return (config or LLMConfig.from_env()) is not None


def _post(config: LLMConfig, payload: dict) -> dict:
    url = config.base_url.rstrip("/") + "/chat/completions"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        raise LLMError(f"HTTP {exc.code}: {body}") from exc
    except Exception as exc:  # noqa: BLE001 - network errors are surfaced to the user
        raise LLMError(str(exc)) from exc


web_request = ContextVar("llm_web_request", default=None)


def chat(config: LLMConfig, messages: list[dict], temperature: float = 0.0) -> str:
    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    if urlsplit(config.base_url).hostname == "api.deepseek.com":
        payload["thinking"] = {"type": "disabled"}
    def send(remaining=None):
        limit = config.max_tokens if remaining is None else min(config.max_tokens, remaining)
        return _post(config, {**payload, "max_tokens": limit})

    request = web_request.get()
    data = request(send) if request else send()
    try:
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise LLMError("LLM 输出已截断（finish_reason=length）")
        content = choice["message"]["content"]
        if not isinstance(content, str):
            raise LLMError("LLM 未返回文本")
        return content
    except (AttributeError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("unexpected completion response") from exc


def repair_rules(config: LLMConfig, rules_text: str, inventory: list[dict],
                 spec: dict, diagnostics: dict, image_uri: str | None = None) -> dict:
    messages = [
        {"role": "system", "content": _system_prompt(rules_text)},
        {"role": "system", "content": REPAIR_PROMPT},
        {
            "role": "user",
            "content": (
                f"=== OFFICIAL RULES ===\n{rules_text}\n\n"
                "=== DRAWN ELEMENTS ===\n"
                + compact_json(inventory)
                + "\n\n=== CURRENT SPEC ===\n"
                + compact_json(spec)
                + "\n\n=== DIAGNOSTICS (solve got stuck) ===\n"
                + compact_json(diagnostics)
                + "\n\nReturn the corrected full spec as JSON."
            ),
        },
    ]
    if image_uri:
        messages[-1]["content"] = [
            {"type": "text", "text": messages[-1]["content"]},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]
    last_error = ""
    for _ in range(2):
        reply = chat(config, messages)
        try:
            return parse_json_reply(reply)
        except (LLMError, ValueError) as exc:
            last_error = str(exc)
            messages.append({"role": "user", "content": "Return one valid compact JSON object."})
    raise LLMError(f"failed to repair rules: {last_error}")


def parse_json_reply(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("reply did not contain JSON")
    decoded = json.loads(text[start:end + 1])
    if "unsupported" in decoded:
        reasons = decoded["unsupported"]
        if not isinstance(reasons, list) or not reasons or any(
            not isinstance(reason, str) or not reason.strip() for reason in reasons
        ):
            raise LLMError("unsupported must be a nonempty array of reasons")
        return {"unsupported": [reason.strip()[:240] for reason in reasons[:3]]}
    return decoded


def compile_rules(
    config: LLMConfig,
    rules_text: str,
    inventory: list[dict],
    size: int,
    previous: list[dict] | None = None,
    image_uri: str | None = None,
    legend: str | None = None,
    hint: str = "",
) -> dict:
    """Ask the model for a rule spec.  ``previous`` replays repair feedback."""
    text = (
        f"Grid size: {size}x{size}\n\n"
        f"=== OFFICIAL RULES ===\n{rules_text}\n\n"
        "=== DRAWN ELEMENTS ===\n"
        + compact_json(inventory)
    )
    if legend:
        text += "\n\n=== RULE SHEET LEGEND ===\n" + legend
    if hint:
        text += "\n\n=== USER PARSING HINT (verify against the official rules) ===\n" + hint
    content = text
    if image_uri:
        content = [
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]
    messages = [
        {"role": "system", "content": _system_prompt(rules_text)},
        {"role": "user", "content": content},
    ]
    if previous:
        messages.extend(previous)
    last_error = ""
    for _ in range(2):
        reply = chat(config, messages)
        try:
            return parse_json_reply(reply)
        except (LLMError, ValueError) as exc:
            last_error = str(exc)
            messages.append({"role": "user", "content": "Return one valid compact JSON object."})
    raise LLMError(f"failed to compile rules: {last_error}")
