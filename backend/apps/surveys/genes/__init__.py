"""GENES (GenerateSurveys): draft a survey from a prompt with a free-tier AI provider.

Boundaries, on purpose:

* Only the creator's description, language, audience wording and question count are sent, to
  Google Gemini or Groq. No responses, identities, membership records or existing survey data.
* The result is *untrusted*: it is parsed and validated strictly against the limits the survey
  builder enforces. Nothing is persisted here; the creator reviews the draft and the frontend
  saves it through the ordinary creator endpoints.
* API keys live in settings only. They are sent in headers (never URLs), and neither they nor
  the description or the generated text are logged or echoed in errors.
"""

from .content import GenerationRequest, max_questions
from .errors import COSTLY_CODES, GenesError
from .service import GenerationResult, check_availability, generate_survey

__all__ = [
    "COSTLY_CODES",
    "GenerationRequest",
    "GenerationResult",
    "GenesError",
    "check_availability",
    "generate_survey",
    "max_questions",
]
