# Warehouse Management System — API (`warehouse-api`)

Django REST Framework backend for the 5×5 automated shuttle Warehouse Management System.

## Supported Runtime

- **Python:** 3.11 – 3.14 (verified locally on Python 3.14.2)
- **Framework:** Django 6.0 + Django REST Framework + SimpleJWT

## Project Structure

- `config/` — Django settings, URL routing, WSGI/ASGI entrypoints
- `accounts/` — Custom `User` model (`admin`, `auditor`, `technician`), versioned JWT authentication, RBAC permissions, and Admin user management endpoints
- `warehouse/` — `StorageLocation`, `Pallet`, `Shuttle`, `MovementLog`, `DailyOccupancySnapshot`, atomic transfer services, REST endpoints, and `seed_demo` management command
- `evaluation.json` — Local evaluation runner configuration (`ready_path`, `setup_commands`, `env`)

## Local Setup & Execution (SQLite)

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

Set demo account environment variables (or copy `.env.example` to `.env` for local runs):

```bash
export EVAL_ADMIN_USERNAME=demo_admin
export EVAL_ADMIN_PASSWORD=<disposable-admin-password>
export EVAL_AUDITOR_USERNAME=demo_auditor
export EVAL_AUDITOR_PASSWORD=<disposable-auditor-password>
export EVAL_TECHNICIAN_USERNAME=demo_technician
export EVAL_TECHNICIAN_PASSWORD=<disposable-technician-password>
```

Run migrations, seed demo data idempotently, and start the server:

```bash
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

### `SQLITE_PATH` Support

If `SQLITE_PATH` is set, Django uses that SQLite file path (creating parent directories if needed). When `SQLITE_PATH` is unset and `DATABASE_URL` is set, Django connects to the configured relational database (e.g., Supabase PostgreSQL). When neither is set, Django defaults to `./db.sqlite3`.

## Hosted Deployment (Supabase PostgreSQL + Render / Koyeb)

1. Provision a free PostgreSQL database on **Supabase** (note: for IPv4-only hosts like Render free tier, use Supabase's **Session Pooler** URI on port `5432` or Transaction Pooler with `sslmode=require`).
2. Configure environment variables on the API host:
   - `DJANGO_SECRET_KEY`: strong random secret
   - `DJANGO_DEBUG`: `false`
   - `DJANGO_ALLOWED_HOSTS`: `<your-api-hostname>`
   - `DATABASE_URL`: `<supabase-postgres-connection-string>`
   - `DB_SSL_REQUIRE`: `true`
   - `CORS_ALLOWED_ORIGINS`: `<your-hosted-ui-https-url>`
   - `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD`, `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD`, `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD`
3. Build command:
   ```bash
   pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py seed_demo
   ```
4. Start command:
   ```bash
   gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
   ```

### Material Differences: Local SQLite vs. Hosted PostgreSQL

- **Concurrency & Locking:** `select_for_update()` performs true row-level locking on PostgreSQL, whereas SQLite locks at the database-file write transaction level (configured with a 20-second lock timeout). Both databases enforce `OneToOneField` slot uniqueness and unique active `pallet_number` constraints atomically.
- **Durability:** Local evaluation uses a local SQLite file via `SQLITE_PATH`; hosted deployment uses managed Supabase PostgreSQL so data persists across container restarts and deployments.
- **Cold Starts / Auto-Pause:** Free-tier backend hosts and Supabase free projects may sleep/pause after inactivity.

## Key Endpoints

- `GET /health/` and `GET /api/health/` — unauthenticated DB readiness check
- `POST /api/auth/login/` — issue JWT access + refresh tokens and user profile
- `POST /api/auth/refresh/` — refresh access token (validates `token_version` & `is_active`)
- `GET /api/auth/me/` — current authenticated user profile
- `GET /api/warehouse/state/` — full 5×5 grid, occupancy summary, and shuttle summary (all authenticated roles)
- `POST /api/warehouse/load/` — load pallet via A1 into free slot (`Technician`, `Admin`)
- `POST /api/warehouse/locations/<code>/unload/` — return pallet to A1 and remove from stock (`Technician`, `Admin`)
- `GET /api/shuttle/` — shuttle identifier, status, and battery level (all authenticated roles)
- `GET /api/auditor/dashboard/` — summary metrics, 7-day history, pallet inventory, and movement log (`Auditor`, `Admin`)
- `GET/POST /api/users/`, `PATCH/DELETE /api/users/<id>/`, `POST /api/users/<id>/reset-password/` — user management (`Admin`)

## Backend Verification

```bash
python manage.py test warehouse --verbosity=2
```
