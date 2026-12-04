# SafeMigrate — Sri Lanka Migrant Worker Recruitment Checker

[![CI](https://github.com/kavix/safemigrate/actions/workflows/ci.yml/badge.svg)](https://github.com/kavix/safemigrate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)

**SafeMigrate** is an AI-powered verification assistant built with **Google ADK**, **Gemini / Groq**, and **Jev (TypeSafe System-1)** to help Sri Lankan migrant workers verify foreign employment agencies, job advertisements, recruitment fees, and employment contracts before paying money or signing anything.

> **Important Disclaimer:** SafeMigrate provides informational checks grounded in official SLBFE data and fixed Python rules—not legal advice. It **never** declares a job *"safe"*. It reports **"No red flags found"**, **"Check these points"**, **"High risk, do not pay or sign"**, or **"Could not verify"**. For official verification or complaints, call the **SLBFE 24-hour hotline: `1989`**.

---

## Architecture & UML Diagrams

> **Detailed Reference:** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete component breakdown, A2A/Telegram workflows, database schema, and a **tool-call linkage & dependency matrix** showing which Python modules, DB tables, and packages each ADK tool uses.

SafeMigrate separates **fast System-1 decisions (Jev)**, **multimodal understanding & translation (Google ADK with Gemini / Groq / Mistral)**, and **facts & scoring (deterministic Python)**.

### 1. Request & Verification Flow (UML Sequence Diagram)

```mermaid
sequenceDiagram
    actor Worker as Migrant Worker (si/ta/en)
    participant Router as Safety Pre-Router (Keywords + Jev)
    participant Agent as Google ADK Agent (Gemini / Groq)
    participant Tools as Deterministic Checkers (Python)
    participant Repo as SafeMigrateRepository (SLBFE Data)
    participant Scorer as Fixed Risk Scorer

    Worker->>Router: Message / Ad Screenshot / Contract Photos
    Router->>Router: check_emergency_signal_tool()
    alt Emergency Abroad / Held Passport
        Router->>Repo: find_contact(situation, country)
        Repo-->>Worker: Immediate Help Mode (SLBFE 1989, Embassy, CID)
    else Pre-Departure Verification
        Router->>Agent: Route intent + language
        Agent->>Tools: lookup_agency / check_license / lookup_vacancy / check_fee
        Tools->>Repo: Query SLBFE records & rules
        Repo-->>Tools: Official records + source_url + last_updated
        Tools-->>Agent: Structured Findings[]
        Agent->>Tools: check_contract_terms / detect_scam_patterns
        Tools-->>Agent: Contract & Scam Findings[]
        Agent->>Scorer: calculate_risk_score_tool(findings)
        Scorer-->>Agent: RiskVerdict (Score + Verdict Band)
        Agent-->>Worker: Plain-language Report + Citations + SLBFE 1989
    end
```

### 2. Core Domain Model (UML Class Diagram)

```mermaid
classDiagram
    class SafeMigrateRepository {
        <<interface>>
        +list_agencies() list~AgencyRecord~
        +get_agency_by_id(agency_id) AgencyRecord
        +list_job_orders() list~JobOrderRecord~
        +list_fee_limits() list~FeeLimitRecord~
        +list_contract_rules(country) list~CountryContractRule~
        +list_contacts() list~OfficialContact~
    }

    class AgencyRecord {
        +str id
        +str name
        +str license_no
        +AgencyStatus status
        +date expires_on
        +list~str~ phones
        +str source_url
        +date last_updated
    }

    class JobOrderRecord {
        +str id
        +str agency_id
        +str foreign_employer
        +str country
        +str job_category
        +date approved_on
    }

    class Finding {
        +str checker
        +str label
        +SeverityLevel severity
        +int points
        +str evidence_text
        +str source_url
    }

    class RiskVerdict {
        +VerdictLabel verdict
        +int score
        +bool critical_override
        +bool missing_key_data
        +list~Finding~ findings
    }

    SafeMigrateRepository --> AgencyRecord : provides
    SafeMigrateRepository --> JobOrderRecord : provides
    RiskVerdict *-- Finding : aggregates
```

---

## Key Features

- **Safety Pre-Router (`detect_emergency_signal` + Jev Triage)**: Immediately detects urgent distress abroad (held passport, abuse, unpaid wages, trafficking) — including paraphrased Sinhala, Tamil, or English — and returns SLBFE `1989`, Embassy Labour Section, and Police/CID contacts without asking intake questions.
- **Agency & Clone Detection (`lookup_agency`, `check_license_validity`)**: Fuzzy-matches agency names across English, Sinhala, and Tamil aliases, normalizes Sri Lankan phone numbers (`011...` / `+94...`), detects **clone agencies** (name matches, phone differs), checks license expiry/suspension, and flags owner overlap with cancelled agencies.
- **Vacancy, Fee & Scam Checks (`lookup_vacancy`, `check_fee`, `detect_scam_patterns` + Jev Screen)**: Matches ads against approved SLBFE job orders, compares demanded fees in LKR against published maximums (with outdated-formula warnings), and screens for scam patterns and prompt-injection attempts.
- **Contract Rules & Cross-Checking (`apply_contract_rules`, `cross_check_consistency`)**: Checks salary, daily working hours, illegal fee deductions, passport-retention clauses, unreadable pages, and bait-and-switch mismatches between ads and contracts.
- **Deterministic Risk Scoring (`calculate_risk_score`, `create_handoff_summary`)**: Computes verdicts from fixed point rules in Python (`0–19` *No red flags found*, `20–49` *Check these points*, `50+` or critical override *High risk, do not pay or sign*, missing data *Could not verify*) and generates a privacy-safe handoff summary.
- **Privacy by Design**: Uploaded images are resized/compressed and EXIF-stripped in memory (`preprocess_image`) and never saved to disk; no passport numbers or NICs are stored.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Agent Framework** | Google ADK (`google-adk`), `safemigrate_checker` + 5 specialists |
| **LLM Routing & Fallback** | Gemini (`google-genai`) + Groq / Mistral rotation via `litellm` |
| **System-1 Decision Model** | Jev (`typesafe-sdk`) for fast emergency, intent, language, scam & injection gating |
| **API, Security & A2A** | FastAPI (modular routers + `api/security.py`), `a2a-sdk`, `sse-starlette` |
| **Channels** | Telegram A2A Bot (`safemigrate-telegram`), WhatsApp webhook (`X-Hub-Signature-256`) |
| **Database & Ingestion** | SQLAlchemy (SQLite / Postgres via `psycopg`), `httpx`, `beautifulsoup4` (live SLBFE) |
| **Validation & Matching** | Pydantic v2, `rapidfuzz`, Pillow |
| **Testing** | `pytest` (52 unit & integration tests) |

---

## Project Structure

```text
├── AGENTS.md                        # AAIF-standard repo rules, security & layering invariants
├── Dockerfile & docker-compose.yml  # Postgres, Agency A2A (:8001), Coordinator A2A (:8002), API (:8000), Telegram bot
├── docs/
│   ├── ARCHITECTURE.md              # Component architecture, A2A/Telegram workflows & tool-call dependency matrix
│   └── PROJECT_PLAN.md              # Full technical plan, data model & evaluation plan
├── src/carrer_agent/
│   ├── agent.py                     # Google ADK root_agent entry point
│   ├── a2a_server.py                # A2A ASGI apps (agency_a2a_app & safemigrate_a2a_app)
│   ├── model_router.py              # Multi-provider primary selection & 429/quota fallback
│   ├── telegram_bot.py              # Telegram A2A client bot (per-chat context_id)
│   ├── agents/                      # Coordinator (with RemoteA2aAgent support) + 5 specialists
│   ├── api/
│   │   ├── app.py                   # FastAPI gateway factory + A2A lifespan mount
│   │   ├── schemas.py               # HTTP request models
│   │   ├── security.py              # Admin API-key auth, rate limiter, WhatsApp HMAC, security headers
│   │   └── routers/                 # checks.py, admin.py, agent.py, webhooks.py
│   ├── services/                    # Verification orchestration (verification_service.py)
│   ├── tools/                       # Deterministic checkers + adk_tools.py wrappers
│   ├── ingestion/                   # Live SLBFE parsers, HTTP client & safemigrate-ingest CLI
│   ├── cache/                       # In-memory TTL cache for SLBFE pages
│   ├── repositories/                # SQLAlchemy ORM, SqlSafeMigrateRepository & 53 SEED_CONTACTS
│   ├── evals/                       # Automated evaluation runner & seed cases
│   └── models/schemas.py            # Core Pydantic domain models
└── tests/                           # 52 pytest tests across checkers, API, security, A2A, ingestion & Telegram
```

---

## Quick Start

### 1. Install dependencies
```zsh
uv sync
```

### 2. Configure environment variables
```zsh
cp .env.example .env
```
Edit `.env` and add your keys (`GOOGLE_API_KEY`, optional `GROQ_API_KEY` / `MISTRAL_API_KEY` / `TYPESAFE_API_KEY`, `TELEGRAM_BOT_TOKEN`, and `SAFEMIGRATE_ADMIN_KEY` for production).

### 3. Run Locally

- **Google ADK Dev UI (with traces):**
  ```zsh
  uv run adk web src
  ```
- **FastAPI + Mounted A2A Server (`:8000`):**
  ```zsh
  uv run uvicorn carrer_agent.api.app:app --host 0.0.0.0 --port 8000
  ```
- **Telegram A2A Bot (requires `TELEGRAM_BOT_TOKEN` & `SAFEMIGRATE_A2A_URL`):**
  ```zsh
  uv run safemigrate-telegram
  ```
- **Live SLBFE Data Ingestion:**
  ```zsh
  uv run safemigrate-ingest --letters A   # or omit --letters for all A–Z
  ```
- **Docker Compose (Postgres + A2A + API + optional Telegram profile):**
  ```zsh
  docker compose up --build
  # or include Telegram bot:
  docker compose --profile telegram up --build
  ```

### 4. Run Tests
```zsh
uv run pytest -v
```

---

## Example Prompts to Try

- **Licensed agency:** *"Check Lanka Horizon agency, phone 0112345678."*
- **Clone agency:** *"Check Lanka Horizon, phone 0779999999."*
- **Fee & scam check:** *"They want 250,000 LKR for a UAE Hospitality job and asked me to pay via eZ Cash today."*
- **Emergency Help Mode:** *"I am in UAE and my sponsor took my passport and is not paying me."*

---

## Documentation & Community

- [AGENTS.md](AGENTS.md) — Architecture, safety/PII invariants, and security rules for contributors & AI agents
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Components, A2A/Telegram/SLBFE workflows, and tool-call dependency matrix
- [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) — Full SafeMigrate design, data model, and evaluation plan
- [CONTRIBUTING.md](CONTRIBUTING.md) — How to set up locally and contribute
- [SECURITY.md](SECURITY.md) — Privacy commitments and vulnerability reporting
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Community standards
- [LICENSE](LICENSE) — MIT License
