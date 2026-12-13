lint:
	@$(MAKE) lint-ruff
	@$(MAKE) lint-format
	@$(MAKE) lint-mypy

test:
	pytest -vvvv

test-unit:
	pytest tests/unit

# needs a running Docker daemon: starts throwaway PostgreSQL and Manticore containers
test-integration:
	pytest tests/integration

# calls the real habr.com and YouTube API
test-network:
	pytest tests/network -m network

lint-mypy:
	@mypy .

lint-ruff:
	@ruff check .

lint-format:
	@ruff format --check --quiet

fmt:
	@ruff format
	@ruff check --fix

patch:
	@bumpversion --commit --tag version

build-status:
	@curl -L --silent \
		-H "Accept: application/vnd.github+json" \
		-H "X-GitHub-Api-Version: 2022-11-28" \
		https://api.github.com/repos/kunansy/ReadingTracker/actions/runs \
		| jq '[.workflow_runs | .[] | select(.name == "Build docker image")] | .[0] | .name,.display_title,.status,.conclusion'

# deploy-tracker, deploy-frontend, deploy-backup, deploy-search, deploy-nginx, deploy-firewall,
# deploy-system, deploy-all, deploy-status, deploy-verify
# VERSION=<v> overrides the version pinned in deploy/versions.env for this run
deploy-%:
	@./deploy/deploy.sh $* $(VERSION)

# needs ENV_FILE and LETSENCRYPT_EMAIL; DEPLOY_HOST selects the VM
bootstrap:
	@./deploy/deploy.sh bootstrap

# needs docker
test-nginx:
	./deploy/tests/nginx-smoke.sh

lint-shell:
	shellcheck -x deploy/deploy.sh deploy/remote/*.sh deploy/tests/nginx-smoke.sh deploy/firewall/rollback.sh \
		deploy/system/etc/letsencrypt/renewal-hooks/deploy/reload-nginx

cov:
	coverage run -m pytest
	coverage combine
	coverage report

cov-show:
	coverage report -m

init:
	PYTHONPATH=. python3 tracker/main.py

gen-api:
	python3 -m tracker.openapi_dump frontend/openapi.json
	npm --prefix frontend run gen:api

run:
	PYTHONPATH=. gunicorn tracker.main:app --bind 127.0.0.1:9999 --worker-class asgi --asgi-loop uvloop --reload

DEV_COMPOSE = docker compose -f docker-compose.dev.yml

# the whole stand in Docker, built from this checkout: frontend on :8001, API on :8000
dev:
	$(DEV_COMPOSE) up -d --build

dev-down:
	$(DEV_COMPOSE) down

# also drops the database, the search index and node_modules of the stand
dev-reset:
	$(DEV_COMPOSE) down -v

dev-logs:
	$(DEV_COMPOSE) logs -f

dev-user:
	$(DEV_COMPOSE) exec app python3 -m tracker.auth.cli create $(NAME)

.PHONY: lint test test-unit test-integration test-network lint-format lint-mypy lint-ruff fmt patch cov cov-show init run gen-api bootstrap test-nginx lint-shell dev dev-down dev-reset dev-logs dev-user
