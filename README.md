# Week 7 Assessment - Production AI API (Tasks 1-3)

## Run
    copy .env.example .env   (then set SECRET_KEY)
    docker compose up -d --build --wait
    docker compose exec api python -m scripts.seed
    docker compose exec api pytest -v -s

## Decisions
- JWT (HS256) with sub, tenant_id, role; secret in .env; passwords hashed with bcrypt.
- OAuth2PasswordBearer: missing/expired/tampered token -> 401, wrong role -> 403.
- tenant_id on users, documents, chats. Every query filters by the token tenant.
- Postgres RLS on documents and chats, policy on current_setting('app.tenant_id').
  The API connects as app_user (NOSUPERUSER, FORCE RLS), because superusers bypass RLS.
  Tenant is set per transaction with set_config(..., true).
- users table has no RLS because /login must find a user before the tenant is known.
- Async: asyncpg + SQLAlchemy AsyncSession (/documents, /chat).
  BackgroundTasks = welcome email, Celery = tenant re-index (RLS still limits it to 3 rows).
- JSON logging middleware with X-Request-ID; /health returns 503 when db or llm is down.
- Multi-stage Dockerfile (python:3.11-slim), non-root appuser; compose has healthchecks,
  depends_on service_healthy, named volumes, one network, env_file.

## Results (see docs/ for evidence)
- Task 1: Tenant A GET /documents -> 3 rows | Tenant B document id -> 404 | Expired token -> 401 | 7 tests passed
- Task 2: JSON log with request_id/user_id/tenant_id/path/status/duration_ms; /health 200 then 503 with db stopped
- Task 3: whoami -> appuser | image size single-stage vs multi-stage (see docs/task3_evidence.txt)
  | api, db, redis healthy, qdrant, worker running | data survives down/up (5 documents)

## Not done
Task 4 (AWS) was not attempted because AWS access was not provided.

- Image size: single-stage SINGLE -> multi-stage MULTI (multi-stage drops build tools and pip cache, and uses python:3.11-slim)

- Image size: single-stage 1.87 GB -> multi-stage 361 MB (about 5x smaller). The final image keeps only the runtime on python:3.11-slim, with no build tools or pip cache.
