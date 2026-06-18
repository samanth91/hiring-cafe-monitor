.PHONY: help install install-schedule run status tracker list prepare-resume mark-applied mark-skipped logs clean api
.PHONY: docker-build docker-init docker-run docker-up docker-down docker-logs docker-tracker docker-list docker-shell docker-export
.PHONY: docker-api docker-api-up docker-api-down docker-api-logs docker-api-pipeline

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VENV := $(ROOT)/.venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
MAIN := $(ROOT)/main.py
COMPOSE := docker compose -f $(ROOT)/docker-compose.yml

help:
	@echo "Hiring.cafe monitor"
	@echo ""
	@echo "Local (venv):"
	@echo "  make install            Create venv, install deps + Playwright"
	@echo "  make install-schedule   Install + register macOS LaunchAgent (every 4h)"
	@echo "  make run                Fetch new jobs, notify, auto-build resumes"
	@echo "  make pipeline           Full workflow: fetch -> ATS resumes -> apply"
	@echo "  make apply              Prefill forms for Greenhouse/Lever/Ashby jobs"
	@echo "  make api                Start REST API on :8080"
	@echo "  make prepare-resume     Build tailored resumes for notified jobs"
	@echo "  make marriott-resume    ATS-tailor resume for Marriott SRE posting"
	@echo "  make tracker            Show application pipeline summary"
	@echo "  make status             Show new / resume-ready counts"
	@echo "  make list               List recent tracked jobs"
	@echo "  make list-applied       List jobs you applied to"
	@echo "  make logs               Tail monitor logs"
	@echo "  make mark-applied JOB_ID=xxx NOTES='Applied via Greenhouse'"
	@echo "  make mark-skipped JOB_ID=xxx REASON='Salary too low'"
	@echo ""
	@echo "Docker (portable, any machine):"
	@echo "  make docker-build       Build Docker image"
	@echo "  make docker-init        First-time setup (config + resume templates)"
	@echo "  make docker-run         One-shot job fetch"
	@echo "  make docker-up          Start scheduled monitor (every 4h)"
	@echo "  make docker-down        Stop scheduled monitor"
	@echo "  make docker-logs        Tail container logs"
	@echo "  make docker-tracker     Show tracker inside container"
	@echo "  make docker-list        List jobs inside container"
	@echo "  make docker-shell       Open shell in container"
	@echo "  make docker-export      Save image to hiring-cafe-monitor.tar"
	@echo "  make docker-api         Build + init + start REST API (port 8080)"
	@echo "  make docker-api-down    Stop API container"
	@echo "  make docker-api-pipeline  POST pipeline-example.json to running API"

$(PYTHON):
	@test -x $(PYTHON) || $(MAKE) install

install:
	@echo "Creating virtualenv in $(VENV)..."
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PYTHON) -m pip install -r $(ROOT)/requirements.txt
	$(PYTHON) -m playwright install chromium
	@mkdir -p $(ROOT)/data $(ROOT)/data/resumes $(ROOT)/logs
	@if [ ! -f $(ROOT)/config.json ]; then cp $(ROOT)/config.example.json $(ROOT)/config.json; fi
	@if [ ! -f $(ROOT)/profile.json ]; then cp $(ROOT)/profile.example.json $(ROOT)/profile.json; fi
	@echo ""
	@echo "Install complete. Run: make run"

install-schedule: install
	@bash $(ROOT)/install.sh

run: $(PYTHON)
	$(PYTHON) $(MAIN) run

status: $(PYTHON)
	$(PYTHON) $(MAIN) status

tracker: $(PYTHON)
	$(PYTHON) $(MAIN) tracker

list: $(PYTHON)
	$(PYTHON) $(MAIN) list --limit 20

list-applied: $(PYTHON)
	$(PYTHON) $(MAIN) list --status applied --limit 20

prepare-resume: $(PYTHON)
	$(PYTHON) $(MAIN) prepare-resume --status notified

prepare-all-resumes: $(PYTHON)
	$(PYTHON) $(MAIN) prepare-resume --all

pipeline: $(PYTHON)
	$(PYTHON) $(MAIN) pipeline

apply: $(PYTHON)
	$(PYTHON) $(MAIN) apply

api: $(PYTHON)
	$(PYTHON) $(MAIN) serve

marriott-resume: $(PYTHON)
	$(PYTHON) $(MAIN) prepare-external \
		--url "https://careers.marriott.com/systems-engineer-site-reliability-engineering/job/57AA5B2E8989516A2EB4C05C97828843" \
		--company "Marriott International" \
		--title "Systems Engineer – Site Reliability Engineering"

mark-applied: $(PYTHON)
	@test -n "$(JOB_ID)" || (echo "Usage: make mark-applied JOB_ID=your_job_id [NOTES='...']"; exit 1)
	$(PYTHON) $(MAIN) mark-applied "$(JOB_ID)" $(if $(NOTES),--notes "$(NOTES)",)

mark-skipped: $(PYTHON)
	@test -n "$(JOB_ID)" || (echo "Usage: make mark-skipped JOB_ID=your_job_id REASON='...'"; exit 1)
	@test -n "$(REASON)" || (echo "Usage: make mark-skipped JOB_ID=your_job_id REASON='...'"; exit 1)
	$(PYTHON) $(MAIN) mark-skipped "$(JOB_ID)" --reason "$(REASON)"

logs:
	@tail -f $(ROOT)/logs/monitor.log

clean:
	rm -rf $(VENV) $(ROOT)/data/resumes/*.yaml $(ROOT)/data/resumes/*.pdf

docker-build:
	$(COMPOSE) build

docker-init: docker-build
	$(COMPOSE) run --rm monitor init

docker-run: docker-build
	$(COMPOSE) --profile tools run --rm run-once

docker-up: docker-build
	$(COMPOSE) up -d monitor

docker-down:
	$(COMPOSE) down

docker-logs:
	$(COMPOSE) logs -f monitor

docker-tracker: docker-build
	$(COMPOSE) run --rm monitor tracker

docker-list: docker-build
	$(COMPOSE) run --rm monitor list --limit 20

docker-prepare-resume: docker-build
	$(COMPOSE) run --rm monitor prepare-resume --status notified

docker-mark-applied: docker-build
	@test -n "$(JOB_ID)" || (echo "Usage: make docker-mark-applied JOB_ID=your_job_id [NOTES='...']"; exit 1)
	$(COMPOSE) run --rm monitor mark-applied "$(JOB_ID)" $(if $(NOTES),--notes "$(NOTES)",)

docker-shell: docker-build
	$(COMPOSE) run --rm monitor shell

docker-export: docker-build
	docker save hiring-cafe-monitor:latest -o $(ROOT)/hiring-cafe-monitor.tar
	@echo "Saved $(ROOT)/hiring-cafe-monitor.tar"
	@echo "On another machine: docker load -i hiring-cafe-monitor.tar && make docker-api"

docker-api:
	@bash $(ROOT)/docker/run-api.sh

docker-api-up: docker-build
	@mkdir -p $(ROOT)/data/resumes $(ROOT)/data/logs $(ROOT)/resume
	$(COMPOSE) --profile tools run --rm init
	$(COMPOSE) up api -d
	@echo "API running at http://localhost:$${HCM_API_PORT:-8080}/docs"

docker-api-down:
	$(COMPOSE) down

docker-api-logs:
	$(COMPOSE) logs -f api

docker-api-pipeline:
	@curl -s -X POST "http://localhost:$${HCM_API_PORT:-8080}/api/v1/pipeline" \
		-H "Content-Type: application/json" \
		-d @$(ROOT)/docker/pipeline-example.json | $(PYTHON) -m json.tool