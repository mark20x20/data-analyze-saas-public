# Data Analyze SaaS

A backend-centered AI-assisted data analysis platform for tabular datasets.

The system guides users through a structured analysis workflow — from dataset upload through EDA, preprocessing, feature engineering, modeling, and report generation — with LLM-backed draft/approve flows integrated across all five analysis phases.

---

## Current Implemented Scope

The following capabilities are fully implemented and have been validated end-to-end (Phase 11):

- **Auth / JWT** — signup, login, token-based access
- **Workspace / project / dataset management** — workspace-scoped project isolation, CSV upload and preview
- **EDA** — async background job, per-column statistics, PII detection, context JSON generation
- **Preprocessing** — LLM draft or rule-based plan, approve, async apply
- **Feature engineering** — LLM draft or rule-based plan, approve, async apply
- **Modeling** — experiment config LLM draft or manual, approve, async run with scikit-learn
- **Report generation** — worker-backed rule-based report; synchronous LLM report draft
- **LLM integration** — across all five analysis phases via OpenAI; caching, tracing, structured output validation
- **Workspace usage reporting** — LLM run aggregation by run type and workspace

### Stack

| Component | Technology |
|---|---|
| API | FastAPI |
| Database | PostgreSQL + SQLAlchemy + Alembic |
| Background jobs | Celery + Redis |
| Object storage | MinIO (S3-compatible) |
| Data processing | pandas, scikit-learn |
| LLM | OpenAI API |
| Runtime | Docker Compose |

---

## Repository Structure

```
backend/
  app/
    api/          # Route handlers (thin layer — input parsing, authz, delegate to services)
    services/     # Business logic and orchestration
    db/           # SQLAlchemy models, Alembic migrations, session
    workers/      # Celery app and background task execution
    core/         # Config, security, storage, LLM client, constants
    schemas/      # Pydantic request/response contracts
docker-compose.yml
backend/.env
backend/requirements.txt
backend/alembic.ini
```

Key service files: `service_problem.py`, `service_eda.py`, `service_preprocess.py`, `service_features.py`, `service_modeling.py`, `service_report.py`, `service_llm.py`, `service_authz.py`, `service_usage.py`

---

## Prerequisites

- Docker
- Docker Compose
- An OpenAI API key (required only if testing LLM-backed draft paths)
- Python 3.11+ (optional — only needed if running outside Docker)

---

## Quickstart (Docker)

### 1. Set up environment variables

Copy the example and fill in your values:

```bash
cp backend/.env.example backend/.env
```

At minimum, set:

```dotenv
DATABASE_URL=postgresql://postgres:postgres@db:5432/data_analyze
REDIS_URL=redis://redis:6379/0
S3_ENDPOINT=http://minio:9000
JWT_SECRET=change_me_to_a_strong_secret
OPENAI_API_KEY=your_openai_api_key
```

See [Environment Variables](#environment-variables) below for the full list.

> Never commit real secrets. If a real API key was placed in `.env`, rotate it before committing anything.

### 2. Start the stack

```bash
docker compose up -d --build
```

This starts: PostgreSQL, Redis, MinIO, the FastAPI API, and the Celery worker.

### 3. Verify the API is up

```
GET http://localhost:8000/health
```

Expected response:

```json
{"status": "ok"}
```

### 4. Browse the API docs

```
http://localhost:8000/docs
```

### 5. MinIO console

```
http://localhost:9001
```

Default credentials: `minioadmin` / `minioadmin` (local only — change for any real deployment)

---

## Environment Variables

All settings are loaded from `backend/.env` through `app/core/config.py`. Docker Compose also injects overrides for container-internal hostnames.

| Variable | Description | Example |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://postgres:postgres@db:5432/data_analyze` |
| `REDIS_URL` | Redis connection string | `redis://redis:6379/0` |
| `S3_ENDPOINT` | MinIO/S3 endpoint | `http://minio:9000` |
| `S3_BUCKET` | Storage bucket name | `data-analyze` |
| `S3_ACCESS_KEY` | Storage access key | `minioadmin` |
| `S3_SECRET_KEY` | Storage secret key | `minioadmin` |
| `JWT_SECRET` | JWT signing secret | (strong random string) |
| `OPENAI_API_KEY` | OpenAI API key | `sk-...` |
| `OPENAI_MODEL_DEFAULT` | Default LLM model | `gpt-4.1-mini` |

Inside Docker containers, use service hostnames (`db`, `redis`, `minio`) — not `localhost`.

---

## End-to-End Workflow

The full analysis flow after starting the stack:

1. **Signup** — `POST /auth/signup`
2. **Login** — `POST /auth/login` → copy JWT token
3. **Create project** — `POST /projects`
4. **Upload dataset** (CSV) — `POST /datasets/upload`
5. **Preview dataset** — `GET /datasets/{dataset_id}/preview`
6. **Run EDA** — `POST /analysis/eda/run` → returns `job_id`
7. **Poll job** — `GET /jobs/{job_id}` until `status == "completed"`; extract `session_id` from `result_json` — required for all subsequent steps
8. **Fetch EDA result** — `GET /analysis/eda/latest?session_id=...`
9. **Problem draft** — `POST /analysis/problem/draft` (requires `session_id`) → approve
10. **Preprocess plan** — LLM draft or rule-based → approve → `POST /analysis/preprocess/apply` → poll job
11. **Feature plan** — LLM draft or rule-based → approve → `POST /analysis/features/apply` → poll job
12. **Experiment** — LLM config draft → approve → `POST /analysis/model/{experiment_id}/run`; or manual config → `POST /analysis/model/run` directly → poll job
13. **Report** — `POST /analysis/report/generate` (rule-based worker job) or `POST /analysis/report/draft` (synchronous LLM)
14. **Fetch report** — `GET /analysis/report/latest?experiment_id=...`

> EDA must run before the problem draft step. The `session_id` returned by the EDA job is required by all subsequent analysis steps.

For the complete step-by-step smoke test flow see [`docs/claude code/docs/development.md`](docs/claude%20code/docs/development.md#19-suggested-manual-smoke-test-flow).

---

## Documentation Map

| Document | Contents |
|---|---|
| [`docs/claude code/docs/api.md`](docs/claude%20code/docs/api.md) | Full API route reference |
| [`docs/claude code/docs/architecture.md`](docs/claude%20code/docs/architecture.md) | System architecture and component design |
| [`docs/claude code/docs/database.md`](docs/claude%20code/docs/database.md) | Database schema, table-by-table reference |
| [`docs/claude code/docs/development.md`](docs/claude%20code/docs/development.md) | Local development guide, workflow, service layer notes |
| [`docs/claude code/implementation-roadmap.md`](docs/claude%20code/implementation-roadmap.md) | Phase-by-phase implementation plan and current status |
| [`docs/claude code/progress-log.md`](docs/claude%20code/progress-log.md) | Step-by-step record of completed implementation work |

---

## Known Limitations

These are current gaps in the implementation — acknowledged rather than hidden:

- **Worker failure payloads** — all five background tasks use a flat `{"error": "..."}` format in `result_json`; the structured `AppError` shape is not yet adopted for workers
- **Auth error response shape** — auth routes (`/auth/signup`, `/auth/login`, `/auth/me`) return FastAPI's `{"detail": "..."}` shape; all other routes use the `{"ok": false, "error": {...}}` shape
- **`result_contexts`** — the table exists in the ORM but is not yet a live runtime layer; nothing writes to it at runtime
- **`context_packs`** — referenced in design documents; not yet implemented as a database table or runtime layer
- **`llm_runs.cost_usd`** — stored as `String(32)`; functional at runtime but prevents SQL-level cost aggregation (Phase 13 will correct the column type)
- **LLM report generation is synchronous** — the LLM report draft path runs in the request thread; async worker-backed LLM report generation is not yet implemented
- **SaaS governance features** — multi-member workspaces, plan tiers, billing, audit logging, and admin console are planned but not implemented

---

## Roadmap Status

| Phase | Description | Status |
|---|---|---|
| Phases 1–11 | Core backend implementation through end-to-end validation | Complete |
| Phase 12 | Documentation sync pass (api.md, architecture.md, database.md, development.md, README) | Nearly complete |
| Phase 13 | Backend cleanup — worker payload standardization, auth error shape, `cost_usd` type fix | Planned |
| Later | Test coverage, production hardening, SaaS governance features | Planned |

---

## Development Notes

- **Current code is the source of truth** — when docs and code disagree, trust the code
- **Keep changes small and safe** — prefer additive edits; avoid sweeping refactors unless scoped
- **Schema changes require migrations** — never change `app/db/models.py` without a corresponding Alembic migration
- **Routes stay thin** — business logic belongs in `app/services/`, not in route handlers or Celery tasks
- **Use `service_authz.py`** for access control — do not add ad hoc ownership checks in routes
- **LLM integration pattern** — LLM proposes structured JSON; system validates; user approves; system executes deterministically

For a full breakdown of the development environment, service layer conventions, and analysis flow, see [`docs/claude code/docs/development.md`](docs/claude%20code/docs/development.md).
