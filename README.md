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
| **Agent Framework** | Google ADK (`google-adk`) + Gemini (`google-genai`) |
| **System-1 Decision Model** | Jev (`typesafe-sdk`) for fast emergency, intent, language, scam & injection gating |
| **Core Language** | Python 3.12+ managed with `uv` |
| **Validation & Matching** | Pydantic v2, `rapidfuzz`, Pillow |
| **Testing** | `pytest` (25 unit & integration tests) |

---

## Project Structure

```text
├── docs/
│   └── PROJECT_PLAN.md              # Full technical plan, architecture & function reference
├── src/carrer_agent/
│   ├── agent.py                     # Google ADK root_agent (safemigrate_checker)
│   ├── models/schemas.py            # Pydantic models for records, findings, and verdicts
│   ├── repositories/                # Repository interface + seeded SLBFE sample data
│   └── tools/
│       ├── adk_tools.py             # JSON-serializable ADK FunctionTool wrappers
│       ├── agency.py                # Fuzzy agency matching, clone & license checks
│       ├── contract.py              # Contract rule checker & ad-vs-contract cross-checker
│       ├── jev_decisions.py         # Jev System-1 triage & scam/injection screening
│       ├── preprocessing.py         # In-memory image resize & EXIF stripping
│       ├── safety.py                # Emergency pre-router & official contact finder
│       ├── scoring.py               # Fixed-rule risk scorer & handoff summary
│       └── vacancy_fee.py           # Job order lookup, fee limit check & scam rules
└── tests/                           # Pytest suite across all checkers and ADK tools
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
Edit `.env` and add your keys:
```env
GOOGLE_API_KEY=your-gemini-api-key-here
SAFEMIGRATE_MODEL=gemini-2.5-flash

# Optional: enables Jev System-1 triage & semantic scam/injection screening
TYPESAFE_API_KEY=your-typesafe-api-key-here
JEV_MODEL=jev-latest
```

### 3. Run the Google ADK Web UI
```zsh
uv run adk web src
```
Open the local URL printed in the terminal (usually `http://127.0.0.1:8000`) and select **`carrer_agent`**.

### 4. Run in Terminal (CLI)
```zsh
uv run adk run src/carrer_agent
```

### 5. Run Tests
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

- [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) — Full SafeMigrate design, data model, evaluation plan, and function reference
- [CONTRIBUTING.md](CONTRIBUTING.md) — How to set up locally and contribute
- [SECURITY.md](SECURITY.md) — Privacy commitments and vulnerability reporting
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Community standards
- [LICENSE](LICENSE) — MIT License
