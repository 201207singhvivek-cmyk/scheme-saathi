# Scheme Saathi

**Messy notice in, checked checklist out.**

A citizen photographs a government notice, forwards a WhatsApp message, or leaves a voice
note in Hindi. Scheme Saathi reads it with Google Gemini, turns it into a structured
checklist — what you get, who qualifies, which papers to bring, by when, where to apply —
and then **refuses to suggest any action until every claim has been verified** against the
source. Anything it cannot verify goes into a "confirm this yourself" list instead of being
stated as fact.

Built for Cloud Run. Runs fully offline with a stub processor, so you can demo and test
without an API key.

---

## Why the verification layer is the product

The dangerous failure in this domain is not "the model returned nothing". It is the model
returning something *plausible*: an extra document ("also bring a ration card copy"), a
deadline copied from a similar scheme last year, a `.com` lookalike of a `.gov.in` portal.
A citizen acts on that, travels to an office, and loses a day — or misses a real deadline.

So every field has to pass four gates before it reaches the "Next steps" panel:

| Gate | What it does | Where |
|---|---|---|
| 1. Schema | The response must parse into a strict Pydantic model (`response_schema` on the Gemini call). No prose, no half-JSON. | `app/schemas.py`, `app/gemini_client.py` |
| 2. Grounding | Every claim must carry a `source_quote`, and ≥78% of that quote's words must actually appear in the transcription. No quote, no claim. | `app/verifier.py` |
| 3. Critic | A **second** Gemini call with an adversarial prompt (`temperature=0`) judges each claim: supported / unsupported / contradicted. Plausible-but-absent is still *unsupported*. | `app/prompts.py`, `app/verifier.py` |
| 4. Rules | Plain Python: past deadline, unparseable date, non-HTTPS link, non-government domain, bad helpline length, empty checklist. Catches what a language model states politely and wrongly. | `app/rules.py` |
| + Cross-read (media) | For photos, PDFs, and audio, an independent second OCR/ASR pass checks numbers, dates, and document names. Any disagreement downgrades to `needs_confirmation` and shows both readings. | `app/gemini_client.py`, `app/verifier.py` |

Then the action gate: `POST /api/analyze` returns `actions.allowed = false` whenever any
claim is flagged. The browser cannot flip that. Only `POST /api/acknowledge` — where the
human ticks each flagged item — unlocks the steps, and even then the step text separates
*"carry these documents"* (verified) from *"you confirmed these yourself"* (not verified).

**Demo moment:** run the offline stub. It always appends one document the notice never
printed. Watch it get caught, and watch the Next-steps panel stay locked until you tick it.

---

## Architecture

```
   Photo / voice note / pasted text
              │
              ▼
   ┌──────────────────────────────┐
   │  FastAPI on Cloud Run        │   one container, static UI + API
   │  ├─ validate upload (magic bytes, 8 MB cap, allowlist)
   │  ├─ client-side image downscale (<=1600px JPEG, HEIC guide)
   │  ├─ kill switch (SAATHI_DISABLED) + per-IP & daily caps
   │  ├─ structured JSON logs (zero PII, zero content)
   │  ├─ Gemini: extract → SchemeExtraction (JSON schema enforced)
   │  ├─ Gemini: independent_read (for image/audio/PDF uploads)
   │  ├─ Gemini: critic  → per-claim verdicts
   │  ├─ rules engine    → deterministic findings
   │  ├─ grounding check → quote vs transcription + cross-read check
   │  └─ stateless HMAC  → signed acknowledgement token (30 min TTL)
   └──────────────────────────────┘
              │  decision: ready | needs_confirmation | blocked
              ▼
   Accessible page: badges per claim, confirm-yourself list,
   Next steps locked until every flag is acknowledged, read-aloud, print
```

Files:

```
app/
  main.py           routes: /, /api/analyze, /api/acknowledge, /api/health
  config.py         every tunable; the Gemini model id lives here only
  schemas.py        Pydantic models = Gemini response schema = API contract
  gemini_client.py  GeminiProcessor (real) and MockProcessor (offline stub)
  verifier.py       4 gates, decision, action gating
  rules.py          deterministic checks
  prompts.py        extraction prompt + adversarial critic prompt
  pii.py            Aadhaar / phone / email / account masking
  security.py       magic-byte sniffing, rate limiter, security headers
  sessions.py       short-lived sessions for acknowledgement
static/             index.html, app.js, styles.css (no build step, strict CSP)
tests/              28 offline tests
eval/               golden.jsonl + harness.py
Dockerfile          python:3.12-slim, non-root uid 10001
deploy.sh           one command to Cloud Run
```

---

## Run it locally

```bash
pip install -r requirements.txt

# offline, no key needed (stub processor, deterministic)
SAATHI_MOCK=1 uvicorn app.main:app --reload --port 8080
# open http://127.0.0.1:8080
```

### Official scheme search

The scheme finder calls the search endpoint used by the official myScheme website directly;
it does not use Gemini or Tavily. The default endpoint is
`https://search.myscheme.gov.in/api/apisetu/search/schemes`. It uses a Chrome user-agent
because the site rejects urllib's default user-agent, and sends no browser cookies.
`MYSCHEME_AUTOCOMPLETE_URL` can override the endpoint if myScheme changes it. For a
separately subscribed API Setu endpoint, add its server-side credentials to the project-root
`.env` file (keep them private and never put them in frontend code):

```dotenv
MYSCHEME_AUTOCOMPLETE_URL=https://<your-subscribed-endpoint>
MYSCHEME_CLIENT_ID=<your-api-setu-client-id>
MYSCHEME_API_KEY=<your-api-setu-api-key>
```

Restart the server after setting them. Selecting a result displays its official name in
Scheme Saathi and links to its myScheme page when the result includes a scheme slug. The AI
assistant is a separate optional feature and is not called by catalogue search.

With real Gemini in Windows PowerShell (configure the key in the server environment first):

```bash
$env:SAATHI_MOCK = "0"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8080
```

The key is read only by the backend process. Do not put it in frontend files or commit it. Startup checks that the configured model is available; the UI shows **Live AI Mode** only after that check succeeds. If no key is present, analysis returns a setup error instead of simulated results.

Tests and evaluation:

```bash
python -m pytest tests -q          # 28 tests, no network
python eval/harness.py             # stub numbers
GEMINI_API_KEY=... python eval/harness.py --real   # real numbers
```

---

## Deploy to Cloud Run

```bash
PROJECT_ID=your-project bash deploy.sh
```

The script enables the APIs, stores the key in Secret Manager (prompted, never echoed),
grants the runtime service account `secretAccessor`, and deploys from source with
`--set-secrets GEMINI_API_KEY=gemini-api-key:latest`, `--max-instances 3`, 1 GiB, non-root
container, unauthenticated access for a public demo.

Manual equivalent:

```bash
gcloud run deploy scheme-saathi --source . --region asia-south1 \
  --allow-unauthenticated --port 8080 --memory 1Gi --max-instances 3 \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest \
  --update-env-vars GEMINI_MODEL=gemini-3.5-flash-lite
```

The Render deployment also needs `TAVILY_API_KEY` in the service's Environment settings.
Keep it as a secret environment variable; do not add the key to the repository.

**Model id:** set once in `app/config.py` and overridable with `GEMINI_MODEL`. Google retires
Flash models regularly — if you get a 404, check the current model list and change the env
var, not the code.

The scheme-finding assistant uses Tavily Search to find Indian government source pages, then
passes those excerpts to Gemini for an answer. This avoids Gemini Search grounding's separate
quota. Set `TAVILY_API_KEY` in the server environment; Tavily's free plan currently includes
1,000 credits per month, and a basic search uses one credit. The assistant only returns HTTPS
source links whose host is `gov.in` or a subdomain of `gov.in`. If `/api/assistant` returns
`429`, check the relevant Gemini model quota or Tavily usage limit in the matching provider
dashboard.

---

## API

| Route | Purpose |
|---|---|
| `GET /` | Accessible main web app |
| `GET /privacy` | Privacy & data handling notice |
| `GET /api/health` | `{status, disabled, daily_calls, daily_cap, mock, model, version, build}` |
| `POST /api/analyze` | multipart: `file` (image/audio/PDF) **or** `text`, plus `language` (`en` `hi` `ta` `bn` `mr` `te` `kn` `gu`). Returns extraction, per-claim report, action plan (locked or not), `session_id` (signed token). |
| `POST /api/acknowledge` | `{session_id, claim_ids[]}` — the human vouches for flagged items. Returns the recomputed action plan. |
| `POST /api/report` | `{claim_id, reason}` — aggregate-only error feedback (allowlisted reason codes, no free text). |

Errors are honest: `400` no/invalid input, `413` text too long, `415` unsupported/oversized file,
`429` rate limited or quota reached, `502` upstream Gemini failure, `503` maintenance kill switch active.
For assistant `429` errors, the response points to the deployed project and Search grounding limits.

---

## Evaluation

`eval/golden.jsonl` holds six cases (Hindi, English, Marathi, Tamil, Gujarati, plus one
non-scheme message) with the documents and deadline a human expects. The harness reports
document recall, document precision on *verified* documents only, deadline exact match, and
whether traps were caught.

Stub run (offline, deterministic):

```
mean document recall   0.94
mean document precision 0.89
deadline exact match   6/6
traps caught           1/1
```

These are stub numbers — they prove the plumbing, not Gemini's accuracy. Run
`harness.py --real` with a key for the numbers you should quote in a submission. Six cases
is a starter set: replace it with 25–30 real notices you have collected, including blurry
photos and garbled voice notes.

---

## Security

- Gemini key only in Secret Manager, injected as an env var; all model calls are proxied
  server-side, so the browser never sees a key.
- Uploads are read-only in memory: sniffed by magic bytes (the declared Content-Type is
  ignored), capped at 8 MB, allowlisted to JPEG/PNG/WebP/HEIC/PDF/MP3/M4A/WAV/OGG/WebM.
- Nothing is written to disk; sessions expire after 30 minutes.
- Aadhaar, phone, email and long account numbers are masked before any log line.
- Per-IP sliding-window rate limit (20/min) and bounded session memory.
- Response headers: strict CSP (no inline script at all), `nosniff`, `no-referrer`,
  `frame-ancestors 'none'`, no-store.
- Non-root container user, no build tools in the runtime image.

## Accessibility

- Works from a phone: camera capture and in-browser recording (`MediaRecorder`).
- 48px+ targets, 17–18px base type, visible focus rings, skip link, real ARIA tabs with
  arrow-key support, `aria-live` status region, labelled form controls.
- High-contrast toggle (persisted) plus `prefers-reduced-motion` support.
- **Read aloud** via `speechSynthesis` in the chosen Indian language — the primary user may
  read slowly, so the answer is spoken, not only printed.
- Print stylesheet turns the result into a one-page paper checklist to carry to the office.
- Output language selectable across eight Indian languages; quotes stay in the source
  language so they can be matched against the paper notice.

---

## How this maps to the brief

| Requirement | Where |
|---|---|
| Accepts messy input | Photo (camera/upload), voice (record or upload), pasted text, PDF — `static/index.html`, `app/security.py` |
| Gemini structures it | `app/gemini_client.py` with `response_schema=SchemeExtraction`, multimodal `Part.from_bytes` |
| Verifies before suggesting action | Four gates + server-side action lock — `app/verifier.py`, `app/rules.py`, `/api/acknowledge` |
| User-friendly, accessible, secure | Sections above; 28 tests including PII, upload-sniffing and header checks |
| Deployed on Cloud Run | `Dockerfile`, `deploy.sh` |

## Cost per analysis & production controls

- **Model calls per request:**
  - Pasted text: **2** Gemini Flash calls (extract + adversarial critic), ~1,500–2,500 input tokens and ~500–1,000 output tokens total (capped by `MAX_OUTPUT_TOKENS_*`).
  - Photo / PDF / voice note: **3** Gemini Flash calls (extract + independent OCR/ASR pass + critic), ~2,500–4,500 input tokens and ~700–1,400 output tokens total.
  - At typical Gemini Flash list pricing (~USD 0.10–0.15 / 1M input tokens and ~USD 0.40–0.60 / 1M output tokens), **one analysis costs roughly USD 0.0005–0.0015 (~₹0.04–₹0.13)**, plus Cloud Run compute (~₹0.01–₹0.05 per request, with `--min-instances 1` keeping one container warm).
- **Kill switch & caps:** Set `SAATHI_DISABLED=1` to pause model calls (`HTTP 503` maintenance response) and `SAATHI_DAILY_CAP` (default `2000`) to cap daily analyses per instance.
- **Rollback command:**
  ```bash
  gcloud run revisions list --service scheme-saathi --region asia-south1
  gcloud run services update-traffic scheme-saathi --region asia-south1 --to-revisions <PREVIOUS_REVISION>=100
  ```
- **Edge rate limiting & monitoring (recommended before high traffic):**
  - Put an external HTTPS Load Balancer + Serverless NEG + **Cloud Armor** rate-limiting policy in front of Cloud Run (the in-process `RateLimiter` is a per-instance backstop).
  - Add a Cloud Monitoring uptime check on `GET /api/health`, log-based alerts on `HTTP 5xx` and `HTTP 429` spikes, and a Cloud Billing budget alert.

## Limitations (state these before a judge asks)

- Media inputs run through **two independent Gemini passes** (extraction + verbatim OCR/ASR cross-check), which catches transcription disagreements on numbers, dates, and documents, but both passes still use Gemini rather than an external official scheme database. Adding official-corpus retrieval is the highest-value next step.
- The per-IP rate limiter and daily call counter are in-process per instance; Cloud Armor and Cloud Monitoring / Redis are needed for strict global enforcement across multiple instances.
- The stub processor is a demo and test double. It is not a reader — never quote its numbers
  as model accuracy.
- Scheme coverage is one notice at a time. There is no scheme database yet.

## Roadmap

1. Official-corpus retrieval so "verified" means *verified against the department's text*.
2. Firestore sessions + Cloud Armor + budget alerts for a real launch.
3. Voice output through a real TTS in all 22 scheduled languages, not just browser speech.
4. WhatsApp/SMS front door for users without a smartphone browser.
5. Golden set of 30 real notices with a labelled expected output, run in CI on every prompt change.
# scheme-saathi
using the gemini and codex i have maked this project
