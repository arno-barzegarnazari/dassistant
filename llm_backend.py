"""The only file that talks to the language model.

llama.cpp (llama-server) and vLLM offer the same OpenAI-style HTTP API, so
switching between them only means changing LLM_BASE_URL and LLM_MODEL in .env.
"""
import json
import re

import httpx

import config


class LLMError(Exception):
    """The model did not answer; the message is safe to show to the user."""


class LocalLLM:
    def __init__(self, base_url=None, model=None):
        self.base_url = base_url or config.LLM_BASE_URL
        self.model = model or config.LLM_MODEL
        self.usage = {"calls": 0, "tokens_in": 0, "tokens_out": 0}

    def is_ready(self):
        try:
            return httpx.get(f"{self.base_url}/models", timeout=4).status_code == 200
        except httpx.HTTPError:
            return False

    def generate(self, messages, temperature=0.3, max_tokens=600, schema=None):
        """Send chat messages, get text back. With `schema`, the server forces valid JSON."""
        body = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        try:
            reply = httpx.post(f"{self.base_url}/chat/completions", json=body,
                               timeout=httpx.Timeout(config.LLM_TIMEOUT, connect=5))
            reply.raise_for_status()
            data = reply.json()
            text = data["choices"][0]["message"]["content"] or ""
        except httpx.ConnectError as error:
            raise LLMError("The local model is not running. Start it with start_model.bat and try again.") from error
        except httpx.TimeoutException as error:
            raise LLMError("The local model took too long to answer. Close other programs and try again.") from error
        except httpx.HTTPStatusError as error:
            if schema and "does not match" in error.response.text:
                return ""  # the JSON was cut off; generate_json() asks again with more room
            raise LLMError(f"The local model returned an error: {error.response.text[:200]}") from error
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
            raise LLMError(f"The local model stopped while answering ({type(error).__name__}).") from error
        used = data.get("usage") or {}
        self.usage["calls"] += 1
        self.usage["tokens_in"] += used.get("prompt_tokens", 0)
        self.usage["tokens_out"] += used.get("completion_tokens", 0)
        return text.strip()

    def generate_json(self, messages, schema, temperature=0.3, max_tokens=700):
        """Like generate(), but returns a dict. If the JSON was cut off, it retries once with more room."""
        for attempt in range(2):
            text = self.generate(messages, temperature, max_tokens * (attempt + 1), schema)
            match = re.search(r"\{.*\}", text, re.S)
            try:
                data = json.loads(match.group(0)) if match else None
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict) and all(k in data for k in schema["required"]):
                return data
        raise LLMError("The local model gave an unreadable answer twice. Please try again.")
