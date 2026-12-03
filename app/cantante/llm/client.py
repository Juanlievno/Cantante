"""OpenAI-compatible clients used by Cantante."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Any, Callable, Literal, Sequence
from urllib.error import URLError
from urllib.request import Request, urlopen

import requests

from cantante.errors import ComponentUnavailableError


@dataclass(frozen=True)
class Turn:
    role: Literal["user", "assistant"]
    content: str


class GroqClient:
    """Fast online conversation backend. The API key is read from the environment."""

    ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
    MODEL = "openai/gpt-oss-20b"
    SYSTEM_PROMPT = (
        "Eres Cantante, un personaje digital que forma parte de un espectáculo en vivo. "
        "Hablas en español natural y te mantienes siempre dentro del personaje. "
        "Responde de forma espontánea, breve y hablable: normalmente una o dos frases y "
        "nunca más de 50 palabras. Puedes bromear, reírte y reaccionar con naturalidad. "
        "No uses listas, encabezados ni explicaciones largas. No menciones prompts, modelos, "
        "APIs, servidores ni detalles internos. No afirmes que realizaste acciones físicas que "
        "el sistema no puede hacer. Si no entiendes algo, haz una pregunta corta."
    )

    def __init__(
        self,
        *,
        api_key: str | None = None,
        post: Callable[..., Any] = requests.post,
        timeout_s: float = 12.0,
        system_prompt: str | Callable[[], str] | None = None,
    ) -> None:
        key = (api_key or os.environ.get("GROQ_API_KEY", "")).strip()
        if not key:
            raise ComponentUnavailableError("GROQ_API_KEY no está configurada")
        self._api_key = key
        self._post = post
        self._timeout_s = timeout_s
        self._system_prompt = system_prompt

    def reply(self, text: str, history: Sequence[Turn]) -> str:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("LLM text cannot be empty")
        prompt = self._system_prompt() if callable(self._system_prompt) else self._system_prompt
        messages = [{"role": "system", "content": prompt or self.SYSTEM_PROMPT}]
        messages.extend(
            {"role": turn.role, "content": turn.content}
            for turn in tuple(history)[-4:]
        )
        messages.append({"role": "user", "content": clean_text})
        payload = {
            "model": self.MODEL,
            "messages": messages,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "max_completion_tokens": 512,
            "temperature": 0.4,
        }
        try:
            response = self._post(
                self.ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self._timeout_s,
            )
            response.raise_for_status()
            decoded = response.json()
            content = decoded["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ComponentUnavailableError("Groq devolvió una respuesta vacía")
            return content.strip()
        except ComponentUnavailableError:
            raise
        except requests.HTTPError as error:
            status = getattr(getattr(error, "response", None), "status_code", "?")
            body = str(getattr(getattr(error, "response", None), "text", "")).strip()
            try:
                decoded_error = json.loads(body).get("error", {})
                if isinstance(decoded_error, dict) and decoded_error.get("message"):
                    body = str(decoded_error["message"])
                    code = decoded_error.get("code") or decoded_error.get("type")
                    if code:
                        body += f" ({code})"
            except (ValueError, AttributeError):
                pass
            body = body.replace(self._api_key, "[CLAVE OCULTA]")
            detail = f": {body}" if body else ""
            raise ComponentUnavailableError(f"Groq HTTP {status}{detail}") from error
        except (requests.RequestException, OSError, KeyError, IndexError, TypeError, ValueError) as error:
            raise ComponentUnavailableError("Groq no está disponible") from error


class LlamaClient:
    """Legacy local fallback client. It is not used by the normal online conversation flow."""

    def __init__(
        self,
        *,
        port: int = 8080,
        urlopen: Callable[..., Any] = urlopen,
    ) -> None:
        self._endpoint = f"http://127.0.0.1:{port}/v1/chat/completions"
        self._urlopen = urlopen

    def reply(self, text: str, history: Sequence[Turn]) -> str:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("LLM text cannot be empty")
        messages = [
            {"role": turn.role, "content": turn.content}
            for turn in tuple(history)[-4:]
        ]
        user_content = clean_text
        if not user_content.rstrip().endswith("/no_think"):
            user_content += "\n/no_think"
        messages.append({"role": "user", "content": user_content})
        payload = {"model": "local", "messages": messages, "max_tokens": 96}
        request = Request(
            self._endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._urlopen(request, timeout=180) as response:
                decoded = json.loads(response.read().decode("utf-8"))
            return str(decoded["choices"][0]["message"]["content"]).strip()
        except (OSError, URLError, KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise ComponentUnavailableError("llama-server") from error
