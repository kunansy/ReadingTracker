# creates and updates .venv itself; --locked fails when uv.lock is behind pyproject.toml
UV_RUN = uv run --locked

lint: lint-ruff lint-format lint-mypy

test:
	$(UV_RUN) pytest -vvvv

test-unit:
	$(UV_RUN) pytest tests/unit

# needs a running Docker daemon: starts throwaway PostgreSQL and Manticore containers
test-integration:
	$(UV_RUN) pytest tests/integration

# calls the real habr.com and YouTube API
test-network:
	$(UV_RUN) pytest tests/network -m network

lint-mypy:
	@$(UV_RUN) mypy .

lint-ruff:
	@$(UV_RUN) ruff check .

lint-format:
	@$(UV_RUN) ruff format --check --quiet

fmt:
	@$(UV_RUN) ruff format
	@$(UV_RUN) ruff check --fix

patch:
	@$(UV_RUN) bump-my-version bump version

build-status:
	@curl -L --silent \
		-H "Accept: application/vnd.github+json" \
		-H "X-GitHub-Api-Version: 2022-11-28" \
		https://api.github.com/repos/kunansy/ReadingTracker/actions/runs \
		| jq '[.workflow_runs | .[] | select(.name == "Build docker image")] | .[0] | .name,.display_title,.status,.conclusion'

# deploy-tracker, deploy-frontend, deploy-backup, deploy-search, deploy-database, deploy-nginx,
# deploy-firewall, deploy-system, deploy-secrets, deploy-all, deploy-status, deploy-verify
# VERSION=<v> overrides the version pinned in deploy/versions.env for this run
deploy-%:
	@./deploy/deploy.sh $* $(VERSION)

# database-preflight, database-replicate, database-switch, database-abort, database-rollback:
# another major version of PostgreSQL, see "Upgrading PostgreSQL" in README.md
# FORCE=1 lets database-rollback leave the data written since the switch behind
database-%:
	@./deploy/deploy.sh database-$*

# secrets-init, secrets-unseal, secrets-configure, secrets-deploy-token: OpenBao of the stand,
# see "Secrets" in README.md
secrets-%:
	@./deploy/deploy.sh secrets-$*

# needs ENV_FILE, BACKUP_ENV_FILE and LETSENCRYPT_EMAIL; DEPLOY_HOST selects the VM
bootstrap:
	@./deploy/deploy.sh bootstrap

# a new knock sequence for this computer; `make deploy-firewall` puts it on the VM
knock-init:
	@./deploy/knock.sh init

# needs docker
test-nginx:
	./deploy/tests/nginx-smoke.sh

test-secrets:
	./deploy/tests/openbao-smoke.sh

# needs no docker: the steps of deploy/remote/apply.sh against stubs
test-apply:
	./deploy/tests/apply-smoke.sh

# needs docker: the real firewall rules in one container, a client that knocks in another
test-firewall:
	./deploy/tests/firewall-smoke.sh

# needs docker and no container named as those of the stand; DUMP=<file .pgdump> takes the data
# of a backup instead of the test schema
test-database-upgrade:
	./deploy/tests/database-upgrade-smoke.sh

# needs docker compose and jq, no docker daemon
test-compose-policy:
	./deploy/tests/compose-policy.sh

lint-shell:
	shellcheck -x deploy/deploy.sh deploy/knock.sh deploy/remote/*.sh deploy/tests/*.sh deploy/firewall/rollback.sh \
		deploy/openbao/configure.sh deploy/dev/seed_secrets.sh \
		deploy/system/etc/letsencrypt/renewal-hooks/deploy/reload-nginx

cov:
	$(UV_RUN) coverage run -m pytest
	$(UV_RUN) coverage combine
	$(UV_RUN) coverage report

cov-show:
	$(UV_RUN) coverage report -m

init:
	PYTHONPATH=. $(UV_RUN) python3 tracker/main.py

gen-api:
	$(UV_RUN) python3 -m tracker.openapi_dump frontend/openapi.json
	npm --prefix frontend run gen:api

run:
	PYTHONPATH=. $(UV_RUN) gunicorn tracker.main:app --bind 127.0.0.1:9999 --reload

# An --env-file turns the implicit .env off, hence it is named too; versions.env pins the images.
DEV_COMPOSE = docker compose $(if $(wildcard .env),--env-file .env) --env-file deploy/versions.env -f docker-compose.dev.yml

# the whole stand in Docker, built from this checkout: frontend on :8001, API on :8000
dev:
	$(DEV_COMPOSE) up -d --build

# only OpenBao of the stand, with the dev secrets: enough for `make run`, `make init` and `make gen-api`
dev-secrets:
	$(DEV_COMPOSE) run --rm secrets-init

dev-down:
	$(DEV_COMPOSE) down

# also drops the database, the search index and node_modules of the stand
dev-reset:
	$(DEV_COMPOSE) down -v

dev-logs:
	$(DEV_COMPOSE) logs -f

dev-user:
	$(DEV_COMPOSE) exec app python3 -m tracker.auth.cli create $(NAME)

.PHONY: lint test test-unit test-integration test-network lint-format lint-mypy lint-ruff fmt patch build-status cov cov-show init run gen-api bootstrap knock-init test-nginx test-secrets test-apply test-firewall test-database-upgrade test-compose-policy lint-shell dev dev-secrets dev-down dev-reset dev-logs dev-user
