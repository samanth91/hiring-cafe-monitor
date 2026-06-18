# Hiring Cafe Monitor

Monitor [hiring.cafe](https://hiring.cafe) for DevOps/Kubernetes jobs, ATS-tailor resumes per posting, prefill applications on supported ATS platforms, and track everything in a pipeline.

Works locally (macOS/Linux) or via **Docker** on macOS, Linux, and Windows.

## Features

- Fetch and filter jobs from hiring.cafe
- ATS-optimized resume generation (RenderCV YAML → PDF)
- Auto-classify jobs: **semi-auto apply** (Greenhouse/Lever/Ashby) vs **manual apply** (Workday/iCIMS/etc.)
- REST API — submit JSON to run the full pipeline
- SQLite tracker: `new` → `resume_ready` → `ready_for_review` → `applied`

---

## Quick start (Docker — recommended)

Works the same on **macOS, Linux, and Windows**.

### 1. Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (macOS/Windows) or [Docker Engine](https://docs.docker.com/engine/install/) (Linux)
- Your RenderCV resume YAML files (optional — templates are seeded on first run)

### 2. Start the API

**macOS / Linux:**

```bash
git clone <your-repo-url>
cd hiring-cafe-monitor
./docker/run-api.sh
```

**Windows (PowerShell):**

```powershell
git clone <your-repo-url>
cd hiring-cafe-monitor
.\docker\run-api.ps1
```

**Or with Make (macOS/Linux):**

```bash
make docker-api
```

### 3. Verify

| URL | Purpose |
|-----|---------|
| http://localhost:8080/health | Health check |
| http://localhost:8080/docs | Interactive Swagger UI |
| http://localhost:8080/api/v1/pipeline | Run full pipeline |

```bash
curl http://localhost:8080/health
```

### 4. Run the full pipeline

```bash
curl -X POST http://localhost:8080/api/v1/pipeline \
  -H "Content-Type: application/json" \
  -d @docker/pipeline-example.json
```

**Windows PowerShell:**

```powershell
Invoke-RestMethod -Method POST `
  -Uri "http://localhost:8080/api/v1/pipeline" `
  -ContentType "application/json" `
  -Body (Get-Content docker\pipeline-example.json -Raw)
```

### 5. Stop

```bash
docker compose down
# or: make docker-api-down
```

---

## Docker commands reference

```bash
# Build image
docker compose build api

# First-time setup (creates data/config.json, seeds resume templates)
docker compose --profile tools run --rm init

# Start API in background
docker compose up api -d

# View logs
docker compose logs -f api

# One-shot pipeline (CLI inside container)
docker compose --profile tools run --rm pipeline

# Export image for another machine
make docker-export
# On new machine: docker load -i hiring-cafe-monitor.tar && ./docker/run-api.sh
```

### Custom port or API key

```bash
HCM_API_PORT=9090 docker compose up api -d
HCM_API_KEY=my-secret-key docker compose up api -d
# Pass header: -H "X-API-Key: my-secret-key"
```

### Persistent data

Docker mounts two folders from your machine into the container:

| Host folder | Container | Contents |
|-------------|-----------|----------|
| `./data/` | `/data` | config, profile, jobs DB, generated resumes |
| `./resume/` | `/resume` | Your RenderCV YAML templates |

Copy these folders when moving to a new machine.

---

## Local setup (without Docker)

### Prerequisites

- Python 3.11+
- [RenderCV](https://docs.rendercv.com/) installed (`pip install rendercv`)

### Install

```bash
cd hiring-cafe-monitor
make install
```

This creates a venv, installs dependencies, and installs Playwright Chromium.

### Configure

```bash
cp config.example.json config.json   # or edit data/config.json
cp profile.example.json profile.json # or edit data/profile.json
```

Edit `config.json`:

- `search_url` — your hiring.cafe search
- `resume.resume_dir` — path to your RenderCV YAML folder
- `apply.enabled` — set `true` to prefill supported ATS forms

Edit `profile.json` with your name, email, phone, LinkedIn.

### Run

```bash
make pipeline          # fetch → ATS resumes → apply
make run               # fetch new jobs only
make apply             # prefill Greenhouse/Lever/Ashby forms
make tracker           # show pipeline status
make api               # start REST API on :8080
```

---

## REST API

### `POST /api/v1/pipeline`

Submit JSON to run all operations:

```json
{
  "search_url": "https://hiring.cafe/?searchState=...",
  "config": {
    "apply": { "enabled": true, "dry_run": false }
  },
  "profile": {
    "first_name": "Your",
    "last_name": "Name",
    "email": "you@example.com"
  },
  "external_jobs": [
    {
      "url": "https://careers.example.com/job/123",
      "company": "Example Corp",
      "title": "Site Reliability Engineer"
    }
  ],
  "steps": {
    "fetch": true,
    "notify": true,
    "prepare_resumes": true,
    "prepare_all_jobs": true,
    "apply": true,
    "external_jobs": true
  }
}
```

### Other endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/api/v1/tracker` | Pipeline summary + auto/manual classification |
| GET | `/api/v1/jobs?status=resume_ready` | List tracked jobs |
| POST | `/api/v1/jobs/{job_id}/applied` | Mark job as applied |
| POST | `/api/v1/jobs/{job_id}/skipped` | Skip a job |
| GET | `/api/v1/config` | Current config |
| GET | `/api/v1/profile` | Current profile |

Full interactive docs at http://localhost:8080/docs when the server is running.

---

## Application workflow

```
hiring.cafe fetch
       ↓
  filter + track (SQLite)
       ↓
  ATS-tailor resume (PDF per job)
       ↓
  ┌─────────────────────────────────────┐
  │ Greenhouse / Lever / Ashby          │ → semi-auto (form prefilled, you click Submit)
  │ Workday / iCIMS / Taleo / custom    │ → manual (upload PDF yourself)
  └─────────────────────────────────────┘
       ↓
  mark applied / skipped
```

### Semi-auto vs manual

| ATS | Mode |
|-----|------|
| Greenhouse | Semi-auto (`make apply` or API `steps.apply`) |
| Lever | Semi-auto |
| Ashby | Semi-auto |
| Workday, iCIMS, Taleo, custom | Manual |

After manual apply:

```bash
make mark-applied JOB_ID=<job_id> NOTES='Applied via Workday'
```

---

## Project structure

```
hiring-cafe-monitor/
├── api.py                 # FastAPI REST server
├── orchestrator.py        # Pipeline logic (CLI + API)
├── main.py                # CLI entry point
├── resume_builder.py      # RenderCV tailoring
├── ats_optimizer.py       # ATS keyword scoring
├── apply.py               # Playwright apply assist
├── context/               # Resume tailoring context
├── docker/
│   ├── run-api.sh         # macOS/Linux startup
│   ├── run-api.ps1        # Windows startup
│   ├── run-api.bat        # Windows double-click
│   └── pipeline-example.json
├── resume-templates/      # Default RenderCV YAMLs (Docker seed)
├── config.example.json
├── profile.example.json
├── docker-compose.yml
├── Dockerfile
└── Makefile
```

---

## Commit to GitHub

### 1. Initialize repo

```bash
cd hiring-cafe-monitor
git init
git add .
git commit -m "Initial commit: hiring.cafe monitor with REST API"
```

### 2. Create GitHub repo and push

```bash
# Create a new repo on GitHub, then:
git remote add origin https://github.com/<your-username>/hiring-cafe-monitor.git
git branch -M main
git push -u origin main
```

### 3. What is NOT committed (`.gitignore`)

These stay local — never commit secrets or personal data:

- `data/config.json`, `data/profile.json` (use `*.example.json` instead)
- `data/jobs.db`, `data/resumes/`, `data/screenshots/`
- `.venv/`
- `hiring-cafe-monitor.tar`

### 4. First run on a new clone

```bash
git clone https://github.com/<your-username>/hiring-cafe-monitor.git
cd hiring-cafe-monitor
./docker/run-api.sh
# Edit data/profile.json and data/config.json after init creates them
```

---

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `HCM_DATA_DIR` | `./data` | Data directory |
| `HCM_CONFIG` | `data/config.json` | Config file path |
| `HCM_PROFILE` | `data/profile.json` | Profile file path |
| `HCM_DB` | `data/jobs.db` | SQLite database |
| `HCM_RESUME_DIR` | `../resume` | RenderCV YAML folder |
| `HCM_API_HOST` | `0.0.0.0` | API bind host |
| `HCM_API_PORT` | `8080` | API port |
| `HCM_API_KEY` | (empty) | Optional API key |
| `HCM_DISABLE_MACOS_NOTIFY` | `false` | Disable macOS notifications |

---

## Troubleshooting

**Port 8080 already in use:**

```bash
HCM_API_PORT=9090 docker compose up api -d
```

**Resume generation fails in Docker:**

Ensure your YAML templates are in `./resume/`:

```bash
docker compose --profile tools run --rm init
ls resume/
```

**Playwright apply errors in Docker:**

The API container runs Chromium headless with `shm_size: 2gb`. Check logs:

```bash
docker compose logs -f api
```

**`ModuleNotFoundError` locally:**

Always use the venv:

```bash
make install
make run    # uses .venv/bin/python automatically
```

---

## License

MIT — use and modify freely.