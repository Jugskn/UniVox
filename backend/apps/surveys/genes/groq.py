"""GroqCloud (free plan): OpenAI-compatible chat completions with structured output (D-057)."""

from __future__ import annotations

import json
import logging
import math
import re
import urllib.error

from django.conf import settings

from . import content, errors
from .base import Provider, ProviderError, safe_message, token

logger = logging.getLogger(__name__)

API_URL = "https://api.groq.com/openai/v1/chat/completions"
# Groq limits tokens per minute (published: 8,000 for gpt-oss-20b) and a request's output
# ceiling counts against it, so the ceiling follows the question count.
_BASE_OUTPUT_TOKENS = 1800
_TOKENS_PER_QUESTION = 220


def _strict_object(properties: dict) -> dict:
    """Strict mode: every property required and no others; optional values are nullable."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _response_schema() -> dict:
    optional_int = {"type": ["integer", "null"]}
    question = _strict_object(
        {
            "question_type": {"type": "string", "enum": content.QUESTION_TYPES},
            "prompt": {"type": "string"},
            "options": {"type": "array", "items": {"type": "string"}},
            "help_text": {"type": "string"},
            "is_required": {"type": "boolean"},
            "min_selections": optional_int,
            "max_selections": optional_int,
            "text_max_length": optional_int,
        }
    )
    return _strict_object(
        {
            "declined": {"type": "boolean"},
            "title": {"type": "string"},
            "description": {"type": "string"},
            "questions": {"type": "array", "items": question},
        }
    )


def _retry_after(headers) -> int | None:
    value = str((headers or {}).get("retry-after") or "")
    if not re.fullmatch(r"\d{1,6}(?:\.\d+)?", value):
        return None
    return math.ceil(float(value))


class GroqProvider(Provider):
    name = "groq"
    key_setting = "GROQ_API_KEY"
    model_setting = "GROQ_MODEL"
    model_pattern = r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?"
    # Per-minute limits reset within seconds; Retry-After says when.
    quota_default_seconds = 60
    quota_min_seconds = 10

    def build_request(self, req):
        ceiling = min(
            settings.UNIVOX_GENES["MAX_OUTPUT_TOKENS"],
            _BASE_OUTPUT_TOKENS + _TOKENS_PER_QUESTION * req.question_count,
        )
        gpt_oss = self.model().startswith("openai/gpt-oss-")
        payload = {
            "model": self.model(),
            "messages": [
                {"role": "system", "content": content.SYSTEM},
                {"role": "user", "content": content.brief(req)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "survey_draft",
                    "strict": gpt_oss,
                    "schema": _response_schema(),
                },
            },
            "max_completion_tokens": ceiling,
        }
        if gpt_oss:  # reasoning controls that other models reject
            payload["reasoning_effort"] = "low"
            payload["include_reasoning"] = False
        return API_URL, {"Authorization": f"Bearer {self.api_key()}"}, payload

    def extract_text(self, data):
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("no choice")
        first = choices[0]
        message = first.get("message") or {}
        if message.get("refusal") or first.get("finish_reason") == "content_filter":
            logger.warning("GENES provider refused the brief provider=groq")
            raise errors.refused()
        if first.get("finish_reason") != "stop":
            raise ValueError("incomplete generation")
        text = message.get("content")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty content")
        return text

    def parse_error(self, exc: urllib.error.HTTPError) -> ProviderError:
        retry = _retry_after(exc.headers)
        try:
            error = json.loads(exc.read(8192))["error"]
            kind = token(error.get("type"))
            reason = token(error.get("code"))
            message = safe_message(error.get("message")) if exc.code == 403 else ""
        except Exception:
            return ProviderError(retry_seconds=retry)
        return ProviderError(kind, reason, retry, message)

    def is_rejected_generation(self, code, error):
        return code == 422 or (code == 400 and error.reason == "json_validate_failed")

    def is_unexplained_bad_request(self, code, error):
        return code == 400
