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
# https://github.com/Richard-Lynch/template-core/issues/542
# Stay outside the checkout, or ansible-test sees its parent Git index and
# skips the copied tests. Only staged targets own this workspace. Standalone
# static checks must not populate it before the staging guard creates it.
STAGED_CHECKS := ansible-lint ansible-sanity ansible-test ansible-build
$(STAGED_CHECKS) ansible-stage: export ANSIBLE_WORKSPACE := $(HOME)/.cache/ansible-network-check
$(STAGED_CHECKS) ansible-stage: export ANSIBLE_COLLECTIONS_PATH = $(ANSIBLE_WORKSPACE)
$(STAGED_CHECKS) ansible-stage: export ANSIBLE_COLLECTIONS_SCAN_SYS_PATH := false

.PHONY: ansible-stage ansible-stage-test
ansible-stage-test: ## Test archive verification and workspace isolation.
	$(ANSIBLE_UV) run python ../tools/test_stage_collections.py

ansible-stage: ansible-stage-test ## Verify pinned sources and install the test dependencies without Galaxy.
	$(ANSIBLE_UV) run python ../tools/stage_collections.py

$(STAGED_CHECKS): ansible-stage
endif

ifeq ($(IN_DEVCONTAINER),1)
.PHONY: access-role-test
access-role-test: ## Exercise both controller entry points without credentials or providers.
	$(ANSIBLE_UV) run python ../tools/test_access_role.py

ansible-gates: access-role-test
endif
