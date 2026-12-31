# This project's own make targets (seeded by template-core; yours to change). Document each with
# `## ` so `make help` lists it. Keep recipes to single tool or script invocations (logic goes in
# tools/ or a stack's code). The root Makefile includes this file on the host and in the
# devcontainer, before the bridge:
# - most targets go inside the `ifeq` below: on the host, the bridge re-runs them in the devcontainer;
# - a target that must run on the host (it needs your git or gh credentials, or Docker as you) goes
#   outside it, listed in HOST_TARGETS.
#
# HOST_TARGETS += release
# .PHONY: release
# release: ## host: tag and push a release: VERSION=v1.2.3
# 	python3 tools/dev.py dk release tag $(VERSION)

ifeq ($(IN_DEVCONTAINER),1)
# .PHONY: seed
# seed: ## load example data
# 	uv --directory python run python -m mypackage.seed
endif

# This collection keeps galaxy.yml, roles/ and plugins/ at the repo's root (its ansible-devkit
# layout), so the ansible stack's targets (ansible/stack.mk) check and build the root.
ANSIBLE_COLLECTION := .

ifeq ($(IN_DEVCONTAINER),1)
.PHONY: access-role-test route-file-role-test
access-role-test: ## Exercise both controller entry points without credentials or providers.
	$(ANSIBLE_UV) run python ../tools/test_access_role.py

route-file-role-test: ## Run the route file role against a stand-in for Traefik.
	$(ANSIBLE_UV) run python ../tools/test_route_file_role.py

ansible-gates: access-role-test route-file-role-test
endif
