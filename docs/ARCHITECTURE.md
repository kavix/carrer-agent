# SafeMigrate Architecture, Workflows & Tool-Call Reference

This document explains every component in SafeMigrate, how they connect at runtime, the end-to-end workflows, and **exactly which Python modules, database tables, and third-party dependencies are used on every tool call**.

---

## 1. System Components & Services

| Component | Module / Entrypoint | Default Port / Mode | Primary Dependencies | Purpose |
|---|---|---|---|---|
| **FastAPI Gateway** | `carrer_agent.api.app:app` (`api/routers/*`, `api/security.py`, `services/verification_service.py`) | `:8000` (HTTP + mounted A2A) | `fastapi`, `uvicorn`, `pydantic`, `sqlalchemy` | Modular REST routers (`/check/*`, `/admin/*`, `/agent/chat`, `/webhook/whatsapp`), security middleware, plus mounted `safemigrate_a2a_app` (`/.well-known/agent-card.json` & `/`) |
| **Agency A2A Oracle** | `carrer_agent.a2a_server:agency_a2a_app` | `:8001` (A2A) | `a2a-sdk`, `sse-starlette`, `google-adk` | Standalone A2A server exposing `agency_vacancy_agent` + `/.well-known/agent-card.json` |
| **Coordinator A2A Server** | `carrer_agent.a2a_server:safemigrate_a2a_app` | `:8002` (or mounted on `:8000`) | `a2a-sdk`, `sse-starlette`, `google-adk` | Full multi-agent coordinator exposed over A2A; advertises `RAILWAY_PUBLIC_DOMAIN` when deployed on Railway and delegates to `agency_a2a_app` when `SAFEMIGRATE_USE_REMOTE_A2A=true` |
| **Telegram A2A Bot** | `carrer_agent.telegram_bot:cli_main` (`safemigrate-telegram`) | Long-polling | `httpx`, `a2a-sdk`, `python-dotenv` | Worker-facing Telegram bot acting as an A2A client with per-chat `context_id`, URL scheme normalization, and raw-dict response formatting |
| **ADK Dev UI** | `uv run adk web src/carrer_agent` | `:8000` (Dev only) | `google-adk` | Local interactive agent inspector & trace viewer |
| **Coordinator & Specialists** | `carrer_agent.agents.coordinator`, `specialists` | In-process or Remote A2A | `google-adk`, `litellm` | `safemigrate_checker` orchestrating 5 specialist agents |
| **Model Router** | `carrer_agent.model_router` | In-process | `google-adk`, `litellm`, `python-dotenv` | Primary selection (Gemini / Groq / Mistral) + 429/quota fallback |
| **SLBFE Ingestion Pipeline** | `carrer_agent.ingestion.pipeline:cli_main` (`safemigrate-ingest`) | CLI / `/admin/ingest` | `httpx`, `beautifulsoup4`, `pydantic` | Scrapes SLBFE valid agencies, suspended/cancelled agencies, and active job orders |
| **In-Memory Cache** | `carrer_agent.cache.redis_cache` | In-process | stdlib (`json`, `time`) | TTL cache for fetched SLBFE HTML pages during ingestion |
| **SQL Repository** | `carrer_agent.repositories.sql_repository` | SQLite / Postgres | `sqlalchemy`, `psycopg[binary]` | Persists agencies, job orders, fee limits, contract rules, contacts, anonymized checks, and feedback |

---

## 2. End-to-End Workflows

### A. Multi-Agent & A2A Verification Flow (Telegram / ADK / Docker Compose)

```mermaid
flowchart LR
    User["Worker (Telegram / Web / ADK)"] -->|Text / Command| TG["TelegramBotRunner\n(httpx + a2a-sdk)"]
    TG -->|A2A SendMessage\ncontext_id per chat| CoordA2A["safemigrate-coordinator-a2a :8002\n(safemigrate_checker)"]
    API["safemigrate-api :8000\nPOST /agent/chat"] -->|ADK Runner| CoordA2A

    CoordA2A --> Triage["safety_triage_agent"]
    CoordA2A -->|RemoteA2aAgent\nHTTP :8001| AgencyA2A["safemigrate-a2a :8001\n(agency_vacancy_agent)"]
    CoordA2A --> Forensics["contract_forensics_agent"]
    CoordA2A --> Validator["cross_validator_agent"]
    CoordA2A --> Report["risk_report_agent"]

    AgencyA2A --> DB[("SQLite / Postgres\nSafeMigrateRepository")]
    Triage --> DB
    Forensics --> DB
    Validator --> DB
    Report --> DB
```

1. **Triage First (`safety_triage_agent`)**: Every message is checked for abroad emergencies (passport held, abuse, detention) using keyword rules + optional TypeSafe **Jev** System-1 classification (`check_emergency_signal_tool`). If an emergency is detected, `find_contact_tool` returns SLBFE `1989`, Embassy, and CID contacts immediately.
2. **Agency, Vacancy & Fee (`agency_vacancy_agent`)**: In Docker Compose (`SAFEMIGRATE_USE_REMOTE_A2A=true`), `safemigrate-api` and `safemigrate-coordinator-a2a` call `safemigrate-a2a` (`:8001`) over A2A (`RemoteA2aAgent`). It runs fuzzy agency matching, clone phone detection, cancelled-owner overlap, license status, approved SLBFE job order lookup, and fee limit comparison.
3. **Contract & Scam Forensics (`contract_forensics_agent`)**: Scans untrusted ad/contract text for scam patterns and prompt-injection attempts (`detect_scam_patterns_tool`), then checks extracted contract terms against country rules (`check_contract_terms_tool`).
4. **Cross-Validation (`cross_validator_agent`)**: Deduplicates findings, verifies `source_url` citations, and cross-checks offered salary / demanded fee / remaining vacancies against matched SLBFE job orders (`cross_validate_findings_tool`).
5. **Deterministic Scoring & Report (`risk_report_agent`)**: Passes collected findings to `calculate_risk_score_tool` (pure Python scoring — never LLM-invented) and optionally `create_handoff_summary_tool`, then formats a plain-language report in Sinhala, Tamil, or English.

---

### B. Deterministic FastAPI Flow (`/check/agency`, `/check/fee`, `/check/full`)

The modular routers in [`src/carrer_agent/api/routers/`](../src/carrer_agent/api/routers/checks.py) validate HTTP payloads and call [`src/carrer_agent/services/verification_service.py`](../src/carrer_agent/services/verification_service.py) directly, bypassing LLM orchestration for low-latency deterministic JSON responses.

### C. Security Controls (`api/security.py`)

- **Admin Auth (`require_admin_key`)**: `/admin/stats` and `/admin/ingest` require `X-API-Key` or `Authorization: Bearer <SAFEMIGRATE_ADMIN_KEY>` when set, and fail closed (`503`) if `SAFEMIGRATE_ENV=production` without a key.
- **Rate Limiting (`SlidingWindowRateLimiter`)**: Limits `POST /agent/chat` per client IP (`SAFEMIGRATE_RATE_LIMIT_PER_MIN`, default `30`).
- **WhatsApp Signature (`verify_whatsapp_signature`)**: Validates Meta `X-Hub-Signature-256` when `WHATSAPP_APP_SECRET` is configured.
- **Security Headers (`SecurityHeadersMiddleware`)**: Sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on `/check/*` and `/admin/*`.
- **CORS (`CORSMiddleware`)**: Allows browser clients (`safemigrate-ui`, WebMCP tools) from `SAFEMIGRATE_CORS_ORIGINS` for `GET`/`POST`/`OPTIONS` with `Content-Type`, `X-API-Key`, and `Authorization`. Unset defaults to local dev origins; production fails closed.

---

### C. Live SLBFE Ingestion Flow

```mermaid
flowchart LR
    CLI["safemigrate-ingest CLI\nor POST /admin/ingest"] --> Client["SlbfeHttpClient\n(httpx + SafeMigrateCache)"]
    Client -->|GET la_details.asp?agency=A..Z\nla_suspended.asp\nactjobsjsearchdisplay.asp| SLBFE["applications.slbfe.lk"]
    Client --> Parsers["BeautifulSoup Parsers\n(bs4)"]
    Parsers --> Repo["SqlSafeMigrateRepository\n(sqlalchemy + psycopg)"]
    Repo --> DB[("agencies / job_orders")]
```

---

## 3. Tool-Call Linkage & Dependency Matrix

Every ADK tool exposed to the specialist agents lives in [`src/carrer_agent/tools/adk_tools.py`](../src/carrer_agent/tools/adk_tools.py).

| ADK Tool | Specialist Agent Owner | Underlying Python Implementation | Repository / DB Tables Accessed | Dependencies Used During Tool Call |
|---|---|---|---|---|
| `check_emergency_signal_tool` | `safety_triage_agent` | `tools/safety.py::detect_emergency_signal`<br>`tools/jev_decisions.py::jev_triage_message` | None | `typesafe-sdk` (optional, when `TYPESAFE_API_KEY` is set), `pydantic`, stdlib (`re`, `os`) |
| `find_contact_tool` | `safety_triage_agent`, `risk_report_agent` | `tools/safety.py::find_contact` | `official_contacts` | `sqlalchemy` (via `SqlSafeMigrateRepository`), `pydantic` |
| `lookup_agency_tool` | `agency_vacancy_agent` | `tools/agency.py::lookup_agency` | `agencies` | `rapidfuzz` (`fuzz.WRatio` for fuzzy/alias matching), `sqlalchemy`, `pydantic`, stdlib (`re`) |
| `check_license_validity_tool` | `agency_vacancy_agent` | `tools/agency.py::check_license_validity` | `agencies` | `sqlalchemy`, `pydantic`, stdlib (`datetime`) |
| `lookup_vacancy_tool` | `agency_vacancy_agent` | `tools/vacancy_fee.py::lookup_vacancy` | `job_orders` | `rapidfuzz` (job title/employer similarity), `sqlalchemy`, `pydantic` |
| `check_fee_tool` | `agency_vacancy_agent` | `tools/vacancy_fee.py::check_fee` | `fee_limits` | `sqlalchemy`, `pydantic`, stdlib (`datetime`) |
| `detect_scam_patterns_tool` | `contract_forensics_agent` | `tools/vacancy_fee.py::detect_scam_patterns`<br>`tools/jev_decisions.py::jev_screen_scam_signals` | None | `typesafe-sdk` (optional semantic scam/injection gating), `pydantic`, stdlib (`re`) |
| `check_contract_terms_tool` | `contract_forensics_agent` | `tools/contract.py::apply_contract_rules` | `country_contract_rules` | `sqlalchemy`, `pydantic` |
| `cross_validate_findings_tool` | `cross_validator_agent` | `tools/vacancy_fee.py::lookup_vacancy`<br>`tools/contract.py::cross_check_consistency` | `job_orders` | `rapidfuzz`, `sqlalchemy`, `pydantic` |
| `calculate_risk_score_tool` | `risk_report_agent` | `tools/scoring.py::calculate_risk_score` | None | `pydantic` (pure deterministic Python scoring) |
| `create_handoff_summary_tool` | `risk_report_agent` | `tools/safety.py::find_contact`<br>`tools/scoring.py::create_handoff_summary` | `official_contacts` | `sqlalchemy`, `pydantic` |

### Supporting Utilities (Non-ADK / Pre-processing)

| Utility | Module | Purpose | Dependencies Used |
|---|---|---|---|
| `preprocess_image` | `tools/preprocessing.py` | Resizes uploaded ad/contract images and strips EXIF metadata (privacy) before LLM vision | `pillow` (`PIL.Image`, `PIL.ImageOps`) |
| `select_primary_model` / `fallback_on_model_error` | `model_router.py` | Selects Gemini (native ADK) or Groq/Mistral (`LiteLlm`), rotates on 429/quota errors | `google-adk`, `litellm`, `python-dotenv` |
| `ingest_slbfe_all` | `ingestion/pipeline.py` | Scrapes and upserts SLBFE agencies & job orders | `httpx`, `beautifulsoup4`, `sqlalchemy`, `pydantic` |

---

## 4. Database Schema (`SqlSafeMigrateRepository`)

Defined in [`src/carrer_agent/repositories/db_models.py`](../src/carrer_agent/repositories/db_models.py):

- `agencies` — SLBFE-licensed, expired, suspended, and cancelled recruitment agencies (`id`, `name`, `aliases`, `license_no`, `status`, `phones`, `owner_name`, `source_url`, `last_updated`).
- `job_orders` — Approved SLBFE foreign job orders (`agency_id`, `country`, `job_category`, `min_salary_currency`, `min_salary_amount`, `approved_vacancies`, `remaining_vacancies`, `max_chargeable_fee_lkr`).
- `fee_limits` — Published SLBFE maximum chargeable fee limits by country & job category.
- `country_contract_rules` — Country-specific minimum wage, max working hours, and mandatory clauses.
- `official_contacts` — Verified hotlines (SLBFE `1989`, CID) and 50+ Sri Lankan diplomatic missions worldwide (with country alias matching in `tools/safety.py`).
- `verification_checks` — Anonymized check audit log (no PII, no passport/NIC numbers).
- `check_feedback` — User helpfulness feedback linked to `check_id`.

---

## 5. Key Environment Variables

| Variable | Default | Used By |
|---|---|---|
| `GOOGLE_API_KEY` | — | Gemini via Google ADK |
| `SAFEMIGRATE_MODEL` | `gemini-2.5-flash` | `model_router.py` |
| `GROQ_API_KEY` / `MISTRAL_API_KEY` | — | Optional free-tier fallback via `LiteLlm` |
| `TYPESAFE_API_KEY` | — | Optional Jev System-1 emergency/scam screening |
| `SAFEMIGRATE_DATABASE_URL` | `sqlite:///./safemigrate.db` | `SqlSafeMigrateRepository` (`sqlite:///` or `postgresql+psycopg://`) |
| `SAFEMIGRATE_USE_REMOTE_A2A` | `false` | `coordinator.py` (`RemoteA2aAgent` to `SAFEMIGRATE_AGENCY_A2A_URL`) |
| `SAFEMIGRATE_AGENCY_A2A_URL` | `http://localhost:8001` | Coordinator → Agency A2A Oracle |
| `SAFEMIGRATE_A2A_URL` | `http://localhost:8002` | `safemigrate-telegram` → Coordinator A2A Server |
| `TELEGRAM_BOT_TOKEN` | — | `safemigrate-telegram` |
| `SAFEMIGRATE_ENV` | `development` | `api/security.py` (`production` enforces `SAFEMIGRATE_ADMIN_KEY`) |
| `SAFEMIGRATE_CORS_ORIGINS` | dev origins / none in production | `api/app.py` (`CORSMiddleware` allowlist) |
| `SAFEMIGRATE_ADMIN_KEY` | — | `api/security.py` (`X-API-Key` / `Bearer` for `/admin/*`) |
| `SAFEMIGRATE_RATE_LIMIT_PER_MIN` | `30` | `api/routers/agent.py` (`SlidingWindowRateLimiter`) |
| `WHATSAPP_APP_SECRET` | — | `api/security.py` (`X-Hub-Signature-256` verification) |
| `RAILWAY_PUBLIC_DOMAIN` | — | `a2a_server.py` (advertises `https://<domain>:443` in AgentCard) |
| `SLBFE_VERIFY_SSL` | `false` | `SlbfeHttpClient` (`applications.slbfe.lk` TLS chain workaround) |
