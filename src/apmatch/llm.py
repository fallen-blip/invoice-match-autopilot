"""Small client for any OpenAI-compatible endpoint. The published run uses open models served by llama.cpp."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import requests


@dataclass
class Reply:
    text: str
    seconds: float
    prompt_tokens: int
    output_tokens: int
    cut_off: bool = False


class LLM:
    def __init__(self, model: str | None = None, base_url: str | None = None, timeout: float = 300):
        self.model = model or os.environ.get("LLM_MODEL", "qwen3:1.7b")
        self.url = (base_url or os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1")).rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if key := os.environ.get("LLM_API_KEY"):
            self.session.headers["Authorization"] = f"Bearer {key}"

    def ask(self, messages: list[dict], schema: dict, max_tokens: int = 700) -> Reply:
        body = {
            "model": self.model, "messages": messages, "temperature": 0, "seed": 1, "max_tokens": max_tokens,
            "reasoning_effort": "none",
            "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}},
        }
        start = time.perf_counter()
        for attempt in range(4):
            r = self.session.post(f"{self.url}/chat/completions", json=body, timeout=self.timeout)
            if r.status_code not in (429, 500, 502, 503):
                break
            time.sleep(2 ** attempt)
        r.raise_for_status()
        d = r.json()
        choice, usage = d["choices"][0], d.get("usage", {})
        return Reply(choice["message"]["content"] or "", time.perf_counter() - start, usage.get("prompt_tokens", 0),
                     usage.get("completion_tokens", 0), choice.get("finish_reason") == "length")
