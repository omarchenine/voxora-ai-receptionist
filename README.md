# VOXORA

Local-first, **multi-tenant** AI receptionist and appointment management platform.

VOXORA lets many independent businesses share one platform. Each business gets its own
profile, public booking URL, services, staff, opening hours, customers, appointments and
conversations — fully isolated from every other business.

Everything runs **locally**: no paid APIs, no API keys, no cloud AI. The receptionist
agent runs on [Ollama](https://ollama.com); voice uses `faster-whisper` (speech-to-text)
and `Piper` (text-to-speech).

---

## Status

Built in phases. **Phases 1 (Foundation), 2 (Business management), 3 (Booking engine),
4 (AI receptionist), 5 (Browser voice), 6 (Telephony adapter) and 7 (Admin & analytics)
are complete and verified.**

| Phase | Scope | Status |
| --- | --- | --- |
| **1** | Repo structure, design system, FastAPI app, PostgreSQL, SQLAlchemy models, Alembic, auth, multi-tenant access control, seed data | ✅ **Done** |
| **2** | Business onboarding, services, staff, hours, availability | ✅ **Done** |
| **3** | Booking engine, conflict prevention, public booking pages, calendar | ✅ **Done** |
| **4** | AI receptionist (Ollama, 12 typed tools, knowledge base, conversation traces) | ✅ **Done** |
| **5** | Browser voice (faster-whisper + Piper, push-to-talk) | ✅ **Done** |
| **6** | Telephone channel (Asterisk / LiveKit SIP, separate adapter, shared agent) | ✅ **Done** |
| **7** | Platform admin console, cross-tenant metrics, business analytics, audit log | ✅ **Done** |

### What works right now

- **Accounts & auth** — register, login, JWT sessions, bcrypt password hashing.
- **Multi-tenancy** — an organization owns businesses; businesses have owner/staff
  members. Every tenant-scoped request is authorised server-side.
- **Business management** — create a business, edit its profile, publish/unpublish the
  public booking page, manage members.
- **Receptionist settings** — name, tone, greeting and booking rules (notice period,
  advance window, cancellation window, slot interval).
- **Service catalogue** — full CRUD for services (duration, price, currency, buffers,
  active flag) with duplicate-name protection and safe deletion (services with
  appointments cannot be hard-deleted).
- **Staff management** — CRUD for team members, assignment of which services each staff
  member performs, and per-staff weekly availability.
- **Hours & availability** — weekly business hours, per-staff working windows, holidays,
  and one-off schedule exceptions (full-day closures or custom windows).
- **Booking engine** — a deterministic availability calculator (business hours × staff
  windows × holidays × exceptions × existing appointments × notice/advance rules ×
  buffers) and a single booking path for create / reschedule / cancel with row-locked
  conflict prevention.
- **Appointments** — dashboard list with date-range, status and staff filters, create a
  booking from real available slots, reschedule to a new slot, cancel, and mark
  completed / no-show.
- **Calendar** — day, week and month views over the live appointment data.
- **Public booking page** — `/business/:slug` shows the business profile, its services and
  real availability, takes a booking, and lets the customer look up and cancel it by
  reference. Only served when the business is published.
- **AI receptionist** — a shared agent engine (Ollama `llama3.2:3b`, local, no API keys)
  answers customers in natural language on the public booking page. It is grounded in a
  per-business system prompt built from the business profile, opening hours, service
  catalogue, staff and booking rules, and it **never invents** services, prices, hours,
  staff, slots or confirmations.
- **12 typed agent tools** — `get_business_information`, `get_services`,
  `get_service_details`, `get_staff`, `check_availability`, `create_customer`,
  `create_appointment`, `get_appointment`, `reschedule_appointment`,
  `cancel_appointment`, `search_business_knowledge`, `request_human_followup`. Every tool
  validates its arguments, runs against the active business context (tenant id is never
  supplied by the model), reuses the deterministic booking engine, is audit-logged, and
  returns safe structured results — internal errors and secrets are never surfaced.
- **Knowledge base** — owners maintain FAQ/policy/service documents; the receptionist
  answers using **local PostgreSQL full-text search** (with an ILIKE fallback). No paid
  embedding service. Questions that aren't covered are escalated instead of guessed.
- **Conversation inbox & trace explorer** — every AI conversation is stored with its
  messages and an operational tool trace (tool chosen, arguments, result, status). Owners
  see customer request → tool activity → final reply. No hidden chain-of-thought is ever
  shown or stored.
- **Browser voice** — a push-to-talk widget on the public booking page runs the **same**
  agent engine through a `browser_voice` channel. Hold the button to speak, release to
  send; audio is transcribed **locally** with `faster-whisper`, answered by the agent, and
  spoken back **locally** with `Piper`. The live transcript, listening / thinking / speaking
  states, error and retry handling, an end-conversation control and the text chat fallback
  are all present. **Raw audio is never stored** — only the text transcript is kept when
  the business has conversation history enabled. The pipeline is channel-independent so
  telephony (Phase 6) reuses it unchanged.
- **Telephone channel** — a **separate telephony adapter** (Asterisk / generic SIP, or
  LiveKit SIP) maps a phone number to a business and feeds caller audio into the **same**
  agent engine over a `phone` channel — the appointment engine never depends on a PBX.
  Inbound calls are resolved to the right tenant from the dialed number, reused
  idempotently by `provider_call_id`, recorded as call sessions, and linked to their
  conversation when history is enabled. Bookings made by voice are tagged with the `phone`
  source. The channel is **disabled by default** and its provider-facing endpoints are
  guarded by a shared secret. See *Setup step 7* and the honesty note below: **real
  telephone calling is not claimed as working until a local SIP integration has been
  tested end to end.**
- **Premium dashboard shell** — landing page, auth pages, onboarding, dashboard overview,
  calendar, appointments, services, staff, conversations, knowledge, telephone, hours &
  availability and settings, with loading / empty / error states.
- **Business analytics** — a tenant-scoped Analytics page built entirely from **real**
  records: appointment totals by status, customers, conversations, and charts of
  appointments by service, staff and source plus conversations by channel. No fabricated
  or projected numbers.
- **Platform admin console** — platform administrators (`is_platform_admin`) get a
  separate, admin-guarded surface: cross-tenant metrics (users, businesses, appointments,
  conversations, active/suspended), a searchable business list with suspend / reactivate,
  a searchable user list, and a cross-tenant audit-log viewer. Every admin endpoint is
  enforced server-side; non-admins receive `403`.
- **Seed data** — three demo businesses ready to explore.

### What is intentionally **not** done yet

The dashboard marks the remaining later-phase area (Customers) as **“Soon”** and does not
fake it. Analytics and the platform admin console are implemented over **real** data only;
nothing is projected or fabricated. The telephone channel (Phase 6) is wired end to end
against a local PBX/SIP gateway, but **real telephone calling is deliberately not claimed
as working**: it requires a carrier or SIP trunk (which may cost money) and an end-to-end
local SIP test. Until then, outbound dialing returns an honest `501` rather than
pretending, and the dashboard shows the caveat in the Telephone page.

---

## Stack

**Frontend** — React 19, TypeScript, Vite, Tailwind CSS, shadcn-style UI primitives,
React Router, Axios, Recharts, Lucide icons.

**Backend** — Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL,
Redis (provisioned, used in later phases).

**Local AI** — Ollama (`llama3.2:3b`) for the agent; `faster-whisper`, `Piper` and
**LiveKit Agents** (+ Silero VAD) for real-time voice.

**Telephony (optional)** — a local SIP stack such as **Asterisk** (or **LiveKit SIP**) as
the PBX. VOXORA talks to it through a pluggable telephony adapter; no paid carrier is
required for local testing, but ordinary PSTN/public numbers do need a carrier or SIP
trunk and **may cost money**.

---

## Prerequisites

- macOS with **Docker Desktop** running
- **Python 3.11+** (3.12 recommended)
- **Node.js 20+**
- [`uv`](https://docs.astral.sh/uv/) (fast Python env/install) — or plain `venv` + `pip`

---

## Setup

### 1. Configure environment

```bash
cp .env.example .env
```

The defaults work for local development. Change `SECRET_KEY` for anything non-local.

### 2. Start PostgreSQL and Redis

```bash
docker compose up -d db redis
```

### 3. Backend

```bash
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt

.venv/bin/alembic upgrade head      # create the schema
.venv/bin/python -m app.seed        # load demo data
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- API: http://127.0.0.1:8000
- Interactive docs: http://127.0.0.1:8000/docs

> **Port already in use?** If something else owns port 8000 on your machine, run the API
> on another port and point the frontend at it:
> `.venv/bin/uvicorn app.main:app --port 8010` and `VITE_API_TARGET=http://127.0.0.1:8010 npm run dev`.

### 4. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 — the dev server proxies `/api` to the backend.

### 5. Local AI (Ollama) — needed for the AI receptionist

Phase 4 needs a local model. Install [Ollama](https://ollama.com) and pull the default
model, then make sure the server is running:

```bash
ollama pull llama3.2:3b    # default OLLAMA_MODEL
ollama serve              # listens on http://localhost:11434
```

Override `OLLAMA_BASE_URL` / `OLLAMA_MODEL` in `.env` if you prefer a different model.
Without Ollama the rest of the app still works; the receptionist replies with a friendly
“temporarily unavailable” message.

### 6. Local speech (browser voice) — optional

Browser voice needs two local speech engines. They are **optional**: without them the app
(and the text chat) still works, and the voice widget simply reports that speech is
unavailable.

```bash
cd backend
uv pip install --python .venv/bin/python faster-whisper piper-tts
```

Speech-to-text uses the `WHISPER_MODEL` setting (default `base`) and downloads the Whisper
model on first use. Text-to-speech needs a Piper voice model — download one and drop it in
`backend/models/piper/`:

```bash
# e.g. the default voice (en_US-amy-medium)
mkdir -p models/piper
# download en_US-amy-medium.onnx and en_US-amy-medium.onnx.json from
# https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/amy/medium
# and place them in models/piper/
```

Point `PIPER_MODEL_PATH` at a specific `.onnx` file, or set `PIPER_VOICE` to change which
voice is loaded from `backend/models/piper/`. You can confirm what the server sees at
`GET /api/v1/public/businesses/<slug>/voice/status`.

### 7. Telephone channel — optional

The telephone channel is **off by default** and is only useful once you have a local SIP
endpoint in front of it. It reuses the *same* agent engine as web chat and browser voice,
so a phone booking goes through the identical deterministic booking engine.

> **Honesty note.** Ordinary PSTN calls and public phone numbers require a carrier or SIP
> trunk and **may cost money**. Real telephone calling is **not** claimed as working until
> a local SIP integration has been tested end to end. Outbound dialing returns `501` until
> a provider capable of dialing is configured.

Enable it in `.env`:

```bash
TELEPHONY_ENABLED=true
TELEPHONY_PROVIDER=generic_sip        # or "livekit"
TELEPHONY_SHARED_SECRET=change-me     # required by the provider-facing endpoints
```

Then restart the API and check readiness:

```bash
curl http://127.0.0.1:8000/api/v1/telephony/status
```

**Asterisk / generic SIP.** Register a phone number for a business on the dashboard
**Telephone** page (or via `POST /api/v1/businesses/current/telephony/phone-numbers`), then
point your dialplan at the provider-facing endpoints:

- `POST /api/v1/telephony/inbound` — start a call (`to`, `from`, `call_id`). VOXORA resolves
  the business from the dialed number and returns a call session id.
- `POST /api/v1/telephony/calls/{id}/audio` — post a chunk of caller speech (raw audio body);
  returns the agent's text reply plus synthesized audio (base64).
- `POST /api/v1/telephony/calls/{id}/hangup` — end the call (and its conversation).
- `GET  /api/v1/telephony/calls/{id}` — inspect a call session.

Send `X-Telephony-Secret: <TELEPHONY_SHARED_SECRET>` on every provider-facing request.
Webhooks are idempotent: repeating an inbound event with the same `call_id` reuses the
existing call session. A SIP softphone (e.g. Linphone, Zoiper) registered to your local
Asterisk instance is enough to test the loop.

**LiveKit SIP (optional).** Set `TELEPHONY_PROVIDER=livekit` and provide `LIVEKIT_URL`,
`LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET`. Install the optional SDK:

```bash
uv pip install --python .venv/bin/python "livekit-api"
```

`GET /api/v1/telephony/status` reports `ready: false` and **why** when the SDK or
credentials are missing, so the channel never silently pretends to be available.

### 8. Real-time voice agent (LiveKit) — optional

The booking page's **Talk to the agent** button opens a real-time, interruptible voice
conversation: speak naturally, hear the receptionist answer, and interrupt it mid-sentence.
It runs entirely on this machine using **LiveKit Agents** for the WebRTC session and
interruption handling, **Silero VAD** for voice-activity detection, **faster-whisper** for
speech-to-text, Ollama for the reply and **Piper** for speech. It reuses the **same** 12
tools and deterministic booking engine as the text chat and the phone channel — the agent
never invents a service, price, hour, slot or confirmation.

The receptionist is tuned to sound like a competent human, not a script. It understands
loose phrasing (a toothache, a broken tooth, "sometime after lunch"), maps it onto the
business's **real** services, and offers **2–3 real numbered slots** ("we have 9:00, 9:15
and 11:15 — which works best?") while remembering which one the caller picked. Availability
requests carry a date and an optional time window, so a request like *"tomorrow between ten
and twelve"* only ever returns slots inside that window (spoken periods such as "morning"
map to a window too), and it never re-asks for something it already knows. Speech
recognition is biased with the business's own vocabulary — its name, its receptionist, and
its active services and staff — which markedly cuts mis-heard names and numbers; a phone
number read back as loose digits is confirmed before it is used.

Because a 3B local model occasionally writes a tool call *by hand* as JSON text instead of
a structured call — and may slip while doing so (dropping the quote **or the colon** on a
key, leaving a trailing comma) — the client repairs and executes that call rather than
showing or speaking raw JSON to the customer. A dropped colon is the slip that matters
most: left unrepaired the whole call was spoken to the caller verbatim and never run, so a
regression test pins the exact string the live model produced.

Three moving parts: the LiveKit server, the local speech/AI stack, and the agent worker.

```bash
# 1. LiveKit server (from docker-compose; runs in --dev mode)
docker compose up -d livekit

# 2. Local STT/TTS models + real-time voice stack (once) + the default LLM
cd backend
uv pip install --python .venv/bin/python faster-whisper piper-tts \
  "livekit-agents==1.9.2" "livekit-api==2.0.1" "livekit-plugins-silero==1.9.2"
ollama pull llama3.2:3b
# Piper voice: drop en_US-amy-medium.onnx (+ .onnx.json) into backend/models/piper/
#   https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/amy/medium

# 3. The agent worker (leave it running in its own terminal)
.venv/bin/python -m app.voice.livekit_agent dev
```

Start the API and frontend as usual, open a published business page (e.g.
`/business/elite-barber-studio`) and click **Talk to the agent**.

Enable it with the `VOICE_AGENT_ENABLED=true` and `LIVEKIT_*` settings in `.env`; the
`docker-compose` LiveKit server runs in `--dev` mode and accepts the `devkey`/`secret`
pair. `GET /api/v1/public/businesses/<slug>/voice/status` reports whether real-time voice
is ready, and the widget hides the button when it is not. Everything is local and free —
no paid API or cloud service is used.

---

## Demo credentials (local only)

| Role | Email | Password |
| --- | --- | --- |
| Platform admin | `admin@voxora.dev` | `Admin12345!` |
| Business owner (Elite Barber Studio) | `owner@elitebarber.dev` | `Demo12345!` |
| Business owner (Smile Dental Clinic) | `owner@smiledental.dev` | `Demo12345!` |
| Business owner (AutoCare Garage) | `owner@autocare.dev` | `Demo12345!` |
| Staff | `adam@elitebarber.dev`, `ryan@elitebarber.dev`, `sara@smiledental.dev`, `karim@smiledental.dev` | `Staff12345!` |

> These are **demo credentials only**. Never reuse them as production defaults.

Seeded businesses:

- **Elite Barber Studio** — Haircut, Beard Trim, Haircut & Beard · staff Adam, Ryan
- **Smile Dental Clinic** — Routine Checkup, Cleaning, Consultation · Dr. Sara, Dr. Karim
  (administrative scheduling only; the receptionist must not diagnose or prescribe)
- **AutoCare Garage** — Oil Change, Vehicle Inspection, Tire Replacement · Mike, Leo

---

## Tests

The suite runs against a dedicated `<db>_test` database created automatically.

```bash
cd backend
.venv/bin/python -m pytest -q
```

Covers **authentication**, **role permissions**, **tenant isolation**, **Phase 2
business management** (services/staff CRUD, service-to-staff assignment, business hours,
staff availability, holidays and schedule exceptions), **Phase 3 booking**
(deterministic availability, conflict prevention, reschedule/cancel, per-staff conflicts,
tenant isolation of appointments, and the public booking flow), **Phase 4 agent
evaluation** — 20+ scenarios that script the model's tool choices and assert real
outcomes: greeting without tools, service/hours/staff lookups, availability parity with
the public endpoint, a valid booking verified in the database, rejected unavailable and
conflicting slots, reschedule/cancel, knowledge answers, escalation for out-of-scope and
medical questions, cross-tenant read blocking, malformed/unknown tools, customer
creation rules, conversation persistence and trace, history opt-out, model-unavailable
handling, unpublished businesses and knowledge isolation — and **Phase 5 browser voice**
(the WebSocket channel streams transcribing → thinking → speaking, a voice turn creates a
real appointment tagged `ai_voice`, the conversation is recorded on the `browser_voice`
channel, empty transcripts ask the customer to repeat without calling the model, missing
speech-to-text reports `unavailable`, missing text-to-speech still returns the text reply,
the model being down reports an error, ending a conversation marks it `ended`, and
unpublished businesses are rejected at the handshake) — and **Phase 6 telephony** (the
channel is disabled by default and reports *why*; the provider secret is enforced; an
inbound event resolves the business from the dialed number; unknown numbers and repeated
webhooks are handled; a call audio turn books a **real** appointment tagged `phone` and
records the conversation on the `phone` channel; the call session links to its
conversation and can be hung up; empty audio, speech-to-text failure and a model outage
each report the honest error; outbound dialing returns `501` instead of pretending;
phone-number CRUD normalizes numbers and rejects duplicates; phone numbers and the call
log are tenant-isolated; and the public voice channel is unaffected by telephony) — and
**Phase 7 admin & analytics** (platform metrics count the rows actually written; the
business and user lists and their search filters; a status change persists and is
audit-logged; missing businesses return `404`, invalid statuses `422` and non-admins
`403`; the audit log filters by business and honours its limit; tenant analytics
aggregate real appointments/customers/conversations by status, service, staff, source and
channel; and both analytics and audit endpoints reject non-members with `403`) — and
**Phase 8 real-time voice** (the receptionist token is bound to the business and hidden
when voice is disabled or the business is unpublished; the Ollama client streams tokens
and surfaces tool calls mid-stream, and recovers a tool call the model wrote as
hand-written JSON text — even one with a slippy key or a dropped colon — so the raw
object is never spoken;
speech recognition is biased with the business's own services, staff and receptionist name;
`check_availability` returns only real numbered slots inside the requested date and time
window and reports an empty window honestly; spoken days like "tomorrow" resolve against
the business's local date; and invented customer details such as `"unknown"` are refused so
no placeholder reaches the calendar).

Tenant isolation is verified against the critical guarantees that one business cannot
read, update, list or modify another business's data even when it supplies the other
business's id directly.

> The agent tests inject a deterministic scripted model, so they don't need Ollama. A
> single opt-in smoke test exercises the real local model:
> `VOXORA_LIVE_AGENT=1 .venv/bin/python -m pytest tests/test_agent.py -q` (requires Ollama
> running with `llama3.2:3b` pulled).

> **Speech recognition is tested on real audio, not typed text.** A typed conversation
> cannot prove the microphone path works, so `tests/test_voice_accuracy.py` synthesizes
> **real waveforms** with the production Piper voice, transcribes them through the
> **real** `faster-whisper` engine and compares the actual transcript with what was said —
> a short proper name (which must come back in Latin script, never decoded as another
> language), spelled-out times, a time window and a phone number read as loose digits. It
> is opt-in because it needs the local speech models, and is skipped by default:
>
> ```bash
> VOXORA_AUDIO_TESTS=1 .venv/bin/python -m pytest tests/test_voice_accuracy.py -q
> ```

### Frontend build

```bash
cd frontend
npm run build     # tsc -b && vite build
```

---

## Project structure

```
Voice/
├── docker-compose.yml          # PostgreSQL 16 + Redis 7
├── .env.example
├── backend/
│   ├── alembic/                # migrations
│   ├── app/
│   │   ├── main.py             # FastAPI app, CORS, /api/v1
│   │   ├── core/               # config, database, security, tenant (access control)
│   │   ├── models/             # SQLAlchemy models (21 tables)
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── ai/                 # llm (Ollama client), context, tools, registry, agent engine
│   │   ├── voice/              # stt (faster-whisper), tts (Piper), pipeline, browser_adapter, telephony_adapter, livekit_agent + livekit_plugins + rooms (real-time)
│   │   ├── api/routes/         # health, auth, businesses, services, staff, schedule, appointments, public, agent, knowledge, conversations, voice, telephony, admin
│   │   ├── services/           # auth, business, catalog, schedule, availability, booking, conversation, knowledge, telephony, admin, audit
│   │   └── seed.py             # demo data
│   ├── models/piper/           # local Piper voice models (gitignored, download separately)
│   └── tests/                  # auth, RBAC, tenant isolation, catalog, schedule, booking, public booking, agent, voice, telephony, admin
└── frontend/
    └── src/
        ├── app/                # router
        ├── components/ui/      # design system primitives
        ├── layouts/            # auth + dashboard shells
        ├── pages/              # landing, auth, onboarding, dashboard, analytics, admin, calendar, appointments, services, staff, conversations, knowledge, telephone, schedule, settings, public booking (AI voice + chat), …
        ├── features/           # auth + business state
        ├── lib/                # api client, storage, constants, datetime, utils
        └── types/
```

---

## How multi-tenancy is enforced

- Every business-owned row carries a `business_id`.
- Tenant-scoped endpoints resolve the active business from the **`X-Business-Id`** header
  and then verify the caller's membership in the database
  (`app/core/tenant.py`).
- The client-supplied business id is **never trusted on its own**: a non-member receives
  `403` whether the business exists or not.
- Mutation endpoints additionally require the **owner** role (`require_owner`).
- Important changes are written to `audit_logs`.

---

## Database

21 tables: `users`, `organizations`, `businesses`, `business_members`,
`business_settings`, `services`, `staff_members`, `staff_services`, `business_hours`,
`staff_availability`, `business_holidays`, `schedule_exceptions`, `customers`,
`appointments`, `conversations`, `conversation_messages`, `agent_tool_calls`,
`knowledge_documents`, `phone_numbers`, `call_sessions`, `audit_logs`.

All timestamps are stored in **UTC** (timezone-aware) and will be displayed in each
business's configured timezone.

---

## Roadmap notes

- **Phase 4** ships the AI receptionist. It reacts to the model's tool choices but all
  permissions and business rules are enforced **server-side**: every tool runs inside the
  active business context, reuses the *same* deterministic booking engine, and the model
  can never invent availability or write an appointment directly.
- **Phase 5** (browser voice) reuses the **same** agent engine via a `browser_voice`
  channel; only speech-to-text and text-to-speech were added around it. Speech-to-text and
  text-to-speech are optional, lazily-loaded local dependencies, so the app never
  hard-fails when they are missing — the voice widget reports what is unavailable and the
  text chat keeps working. The pipeline (`audio → text → agent → audio`) is
  channel-independent, so streaming speech and interruption handling can be added later.
- **Phase 6** (telephony) uses a **separate** telephony adapter
  (`app/voice/telephony_adapter.py`) that turns provider webhooks into call sessions and
  passes caller audio into the **same** shared pipeline/agent engine — the appointment
  engine has **no** dependency on Asterisk or LiveKit. The channel ships **disabled by
  default** and its provider-facing endpoints require a shared secret; readiness is
  reported honestly (including *why* it is unavailable). Ordinary PSTN calls and public
  phone numbers require a carrier or SIP trunk and **may cost money**, so real telephone
  calling is **not** claimed as working until a local SIP integration is tested end to end
  — outbound dialing returns `501` rather than pretending.
- **Phase 7** adds the platform-admin surface (list/suspend businesses, usage metrics,
  user search, audit review) and business analytics over **real** data. The admin
  endpoints live under `/api/v1/admin` and are gated by `get_platform_admin`; the
  tenant-scoped analytics/audit endpoints reuse the same `get_business_context`
  membership check as every other business-owned route, so a non-member is rejected with
  `403`. Both surfaces read aggregates straight from the database — no cached or invented
  numbers.
- **Phase 8** upgrades the browser voice widget to a real-time, interruptible **LiveKit
  Agents** session (Silero VAD + faster-whisper + Ollama + Piper) over WebRTC. The turn
  key is the local model — `llama3.2:3b` replies in ~1–4s, where a reasoning 4B model took
  tens of seconds per tool call. Because that model is weak at date arithmetic and
  timezone offsets, relative days ("tomorrow") and business-local wall-clock times are
  resolved **in the tool layer**, and invented customer details (e.g. `"unknown"`) are
  rejected so a placeholder can never reach the calendar. The session reuses the shared
  agent engine and its 12 tools, so voice, chat and phone all book through the identical
  deterministic booking engine. The LiveKit/TTS/STT layers are wrapped behind the existing
  `app/voice` interfaces, keeping the door open for telephony without a rewrite.
# voxora-ai-receptionist
# voxora-ai-receptionist
# voxora-ai-receptionist
# voxora-ai-receptionist
