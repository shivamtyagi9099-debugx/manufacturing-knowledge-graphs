"""Talks to the local Ollama server (https://ollama.com) over its HTTP API.

Two pre-trained models are used - nothing is trained or fine-tuned in this project:
  * an embedding model (default nomic-embed-text, 768 numbers per text) for vector search
  * a small chat model  (default llama3.2:3b) that turns retrieved facts into an answer
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import urllib.error
import urllib.request
from typing import Any


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, url: str = "http://127.0.0.1:11435", timeout: int = 900):
        self.url = url.rstrip("/")
        self.timeout = timeout
        # Ollama runs on this computer, so never send these requests through a proxy
        # (college and office networks often set one in the system settings).
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # -- HTTP helpers ------------------------------------------------------------
    def _request(self, path: str, payload: dict | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url + path, data=data,
                                     headers={"Content-Type": "application/json"},
                                     method="GET" if payload is None else "POST")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            model = (payload or {}).get("model", "")
            if exc.code == 404 and "not found" in body.lower():
                raise OllamaError(f"Model '{model}' is missing. Reopen Start PanelKG.command to download it.") from None
            raise OllamaError(f"Ollama returned HTTP {exc.code}: {body[:300]}") from None
        except urllib.error.URLError as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {self.url} ({exc.reason}). "
                f"Open Start PanelKG.command and try again.") from None
        except (socket.timeout, TimeoutError):
            raise OllamaError(
                f"Ollama did not finish within {self.timeout} s (LLM_TIMEOUT_S). On a slow laptop set "
                f"LLM_TIMEOUT_S=900 in .env, or ask with --mode kg (one answer) or --no-llm.") from None
        except (ConnectionError, http.client.HTTPException) as exc:
            raise OllamaError(
                f"Ollama closed the connection ({exc.__class__.__name__}); it may have run out of memory. "
                f"Close other apps, or set LLM_NUM_CTX=4096 in .env.") from None

    # -- API -----------------------------------------------------------------------
    def version(self) -> str:
        return self._request("/api/version").get("version", "?")

    def models(self) -> list[str]:
        return [m.get("name", "") for m in self._request("/api/tags").get("models", [])]

    def has_model(self, model: str) -> bool:
        names = self.models()
        wanted = model if ":" in model else model + ":latest"
        return wanted in names or model in names

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        out = self._request("/api/embed", {"model": model, "input": texts, "keep_alive": "15m"})
        vectors = out.get("embeddings")
        if not vectors or len(vectors) != len(texts):
            raise OllamaError(f"Unexpected embedding response from Ollama: {str(out)[:200]}")
        return vectors

    def chat(self, model: str, system: str, user: str, num_ctx: int = 4096,
             temperature: float = 0.0, seed: int = 42) -> tuple[str, dict[str, Any]]:
        out = self._request("/api/chat", {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": temperature, "num_ctx": num_ctx, "seed": seed,
                        "num_predict": 384},
            "keep_alive": "15m",
        })
        text = (out.get("message") or {}).get("content", "")
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()   # reasoning models
        stats = {
            "prompt_tokens": out.get("prompt_eval_count"),
            "answer_tokens": out.get("eval_count"),
            "seconds": round((out.get("total_duration") or 0) / 1e9, 2),
        }
        if stats["prompt_tokens"] and stats["prompt_tokens"] >= num_ctx - 16:
            stats["warning"] = f"prompt filled the whole context window ({num_ctx} tokens); raise LLM_NUM_CTX"
        return text, stats
