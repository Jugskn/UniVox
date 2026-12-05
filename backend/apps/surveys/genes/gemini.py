"""Google Gemini API (free tier), REST ``generateContent`` with a response schema (D-040)."""

from __future__ import annotations

import json
import logging
import math
import re
import urllib.error

from django.conf import settings

from . import content, errors
from .base import Provider, ProviderError, safe_message, setting, token

logger = logging.getLogger(__name__)

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
_THINKING_LEVELS = {"", "minimal", "low", "medium", "high"}
# Statuses that share one enum between different causes (caller location, billing, project
# state, key permissions), so only Google's sentence tells them apart.
_EXPLAINED_STATUSES = {"FAILED_PRECONDITION", "PERMISSION_DENIED"}
_REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}


def _response_schema() -> dict:
    question = {
        "type": "OBJECT",
        "properties": {
            "prompt": {"type": "STRING"},
            "help_text": {"type": "STRING"},
            "question_type": {"type": "STRING", "enum": content.QUESTION_TYPES},
            "is_required": {"type": "BOOLEAN"},
            "options": {"type": "ARRAY", "items": {"type": "STRING"}},
            "min_selections": {"type": "INTEGER"},
            "max_selections": {"type": "INTEGER"},
            "text_max_length": {"type": "INTEGER"},
        },
        # "options" is required so a choice question cannot arrive without its choices.
        "required": ["question_type", "prompt", "is_required", "options"],
        "propertyOrdering": [
            "question_type",
            "prompt",
            "options",
            "help_text",
            "is_required",
            "min_selections",
            "max_selections",
            "text_max_length",
        ],
    }
    return {
        "type": "OBJECT",
        "properties": {
            "declined": {"type": "BOOLEAN"},
            "title": {"type": "STRING"},
            "description": {"type": "STRING"},
            "questions": {"type": "ARRAY", "items": question},
        },
        "required": ["declined", "title", "description", "questions"],
        "propertyOrdering": ["declined", "title", "description", "questions"],
    }


class GeminiProvider(Provider):
    name = "gemini"
    key_setting = "GEMINI_API_KEY"
    model_setting = "GEMINI_MODEL"

    def model(self) -> str:
        return super().model().removeprefix("models/")

    def configuration_problem(self) -> str:
        problem = super().configuration_problem()
        if not problem and setting("THINKING_LEVEL").lower() not in _THINKING_LEVELS:
            problem = "UNIVOX_GENES_THINKING_LEVEL must be empty, minimal, low, medium or high"
        return problem

    def fingerprint_parts(self) -> tuple[str, ...]:
        return (*super().fingerprint_parts(), setting("THINKING_LEVEL"))

    def build_request(self, req):
        config = {
            "responseMimeType": "application/json",
            "responseSchema": _response_schema(),
            "maxOutputTokens": settings.UNIVOX_GENES["MAX_OUTPUT_TOKENS"],
        }
        level = setting("THINKING_LEVEL").lower()
        if level:  # gemini-3.5-flash-lite already defaults to "minimal"; unset unless needed
            config["thinkingConfig"] = {"thinkingLevel": level}
        payload = {
            "systemInstruction": {"parts": [{"text": content.SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": content.brief(req)}]}],
            "generationConfig": config,
        }
        url = f"{API_ROOT}/{self.model()}:generateContent"
        return url, {"x-goog-api-key": self.api_key()}, payload

    def extract_text(self, data):
        if (data.get("promptFeedback") or {}).get("blockReason"):
            logger.warning("GENES provider blocked the brief provider=gemini")
            raise errors.refused()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError("no candidate (blocked or empty)")
        first = candidates[0]
        finish = first.get("finishReason")
        if finish in _REFUSAL_REASONS:
            logger.warning("GENES provider stopped for safety provider=gemini")
            raise errors.refused()
        if finish not in (None, "STOP"):
            raise ValueError("incomplete generation")
        return "".join(p.get("text", "") for p in first["content"]["parts"])

    def parse_error(self, exc: urllib.error.HTTPError) -> ProviderError:
        """Google's error enums (e.g. INVALID_ARGUMENT, API_KEY_INVALID) and retry delay."""
        try:
            error = json.loads(exc.read(8192))["error"]
            name = token(error.get("status"))
            reason, retry = "", None
            for detail in error.get("details") or []:
                reason = reason or token(detail.get("reason"))
                delay = re.fullmatch(r"(\d{1,6}(?:\.\d+)?)s", str(detail.get("retryDelay", "")))
                if delay:
                    retry = math.floor(float(delay.group(1)))
            message = safe_message(error.get("message")) if name in _EXPLAINED_STATUSES else ""
        except Exception:
            return ProviderError()
        return ProviderError(name, reason, retry, message)

    def is_unexplained_bad_request(self, code, error):
        return code == 400 and error.status == "INVALID_ARGUMENT" and not error.reason
