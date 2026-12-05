# GENES dual provider: verification evidence (D-057)

Recorded 2026-12-05 on branch `feat/genes-dual-provider`, local Docker stack `univox-genes-dual`. This is separate
from the academic GENES evaluation, which used Gemini and is unchanged. **Nothing here shows that Groq works from
Render.**

## Official documentation checked
Groq docs (structured outputs, rate limits, reasoning, API reference, errors, model page, deprecations, your data):
`openai/gpt-oss-20b` is listed with strict structured output and has no deprecation notice; `reasoning_effort`
low/medium/high; `include_reasoning`; `retry-after` on 429. The published limit table (30 requests/min, 1,000/day,
8,000 tokens/min, 200,000 tokens/day) does not clearly say which plan it describes. Response headers on the owner's
account showed 1,000 requests/day and 8,000 tokens/minute.

## Live generations (real keys from the ignored local `.env`; synthetic topics; no personal data)
| Case | Provider | Asked / got | Types | Time | Result |
|---|---|---|---|---|---|
| English | Groq | 5 / 5 | all five | 1.1 s | valid |
| Filipino | Groq | 6 / 6 | all five | 1.3 s, 1.4 s | valid (twice) |
| Cebuano | Groq | 5 / 5 | all five | 1.4 s, 1.1 s | valid (twice) |
| English, largest | Groq | 25 / 25 | all five | 2.4 s | valid, within token allowance |
| English regression | Gemini | 5 / 5 | all five | 5.1 s, 3.6 s | valid (twice) |
| Real failover: wrong Gemini key in the test process only | Gemini 400 `API_KEY_INVALID`, then Groq | 3 / 3 | three | 1.7 s | valid draft, `failover=yes` |
| Cooldown then recovery probe across processes (shared Redis) | Gemini skipped, later probed | - | - | - | observed |

The production error (`User location is not supported`) cannot be reproduced locally; it is covered by a mocked test.

## Defect found and corrected
The first live failover reached Groq but the draft was rejected (`bad integer`): a multiple-choice question had
`min_selections: 0`. A capture of four drafts on the same brief showed it once more. Strict mode does not enforce
numeric bounds, so the shared instructions now state them. Validation was not loosened. After the change four further
captures and the repeated failover were valid. This is a small sample, not a measured failure rate.

## Language quality (read by the assistant, not by a native speaker)
- English: clear and relevant.
- Filipino: understandable, with some unnatural or wrong wording (for example "Napakalinisan", "Bilang-bilang").
- Cebuano: structure valid but visibly weaker: grammar errors, mismatched rating labels and some English options
  ("Bus", "Bicycle", "Walk", "Other") even after asking for options in the survey language.
- Creators must review every draft; native-speaker review of both languages is outstanding.

## Automated checks
- Backend: full suite 1,244 passed on the final code. Ruff lint and format, migration check and OpenAPI validation pass.
- Frontend: Create Survey and error-recovery Vitest files 33 passed; ESLint, Prettier, type check, build pass.
- Not run: Playwright browser suite, full Vitest suite, coverage gate, dependency audits (no dependency changed).
  CI runs them on the pull request.
