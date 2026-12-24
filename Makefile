# Common command interface for this repository. AGENTS.md documents every target.
#
# All tools run from the project-local environment (.venv) pinned by uv.lock.
# Only `make setup` installs anything; every other target fails if the
# environment is missing or out of date.

.DEFAULT_GOAL := help

# Never pass real Scout credentials to tests or tools started from here.
unexport SCOUT_WEBHOOK_TOKEN SCOUT_WEBHOOK_URL

UV    := uv
UVRUN := $(UV) run --no-sync

# Skills that ship code. Add a skill's directory name here when it gains
# scripts/ or tests/, and add its scripts/ directory to `pythonpath` in
# pyproject.toml and to the profile in tools/crap/profile.toml.
CODE_SKILLS := scout-research

# Oldest Python that skill scripts must run on (type-checked against it).
SKILL_PYTHON := 3.10

CRAP_DIR      := tools/crap
CRAP_SRC      := $(CRAP_DIR)/crap_tool
CRAP_TESTS    := $(CRAP_DIR)/tests
VERIFY_SKILL  := skills/verify-agent-skills
AUDIT_EXPORT  := build/dependency-audit/requirements.txt

# Which of a skill's code locations exist right now (evaluated when make starts).
skill_scripts = $(if $(wildcard $(1)/scripts/*.py),$(1)/scripts)
skill_tests   = $(if $(wildcard $(1)/tests/*.py),$(1)/tests)

SKILL_SRC_DIRS  := $(foreach s,$(CODE_SKILLS),$(call skill_scripts,$(s)))
SKILL_TEST_DIRS := $(foreach s,$(CODE_SKILLS),$(wildcard $(s)/tests))
UNTESTED_SKILLS := $(foreach s,$(CODE_SKILLS),$(if $(call skill_scripts,$(s)),$(if $(wildcard $(s)/tests),,$(s))))
PY_DIRS         := tools $(wildcard $(CODE_SKILLS) $(VERIFY_SKILL))

# Type-check one skill: scripts strictly, then scripts and tests together.
skill_mypy      = $(UVRUN) mypy --python-version $(SKILL_PYTHON)
typecheck_skill = $(if $(call skill_scripts,$(1)),$(skill_mypy) --strict $(1)/scripts &&) $(if $(call skill_scripts,$(1))$(call skill_tests,$(1)),$(skill_mypy) $(call skill_scripts,$(1)) $(call skill_tests,$(1)) &&)

.PHONY: help setup env-check build test lint static-analysis format format-check \
	dependency-audit quality-crap-test quality-crap quality-crap-report

help:
	@echo "Targets (run from the repository root):"
	@echo "  setup                Create/refresh .venv from uv.lock (the only target that installs)"
	@echo "  build                No compile step: format-check + lint + test"
	@echo "  test                 Run all tests offline (skill tests and tooling tests)"
	@echo "  lint                 ruff check"
	@echo "  static-analysis      mypy (type checks) + bandit (security checks)"
	@echo "  format               ruff format + import sorting (edits source files)"
	@echo "  format-check         ruff format --check (changes nothing)"
	@echo "  dependency-audit     pip-audit of uv.lock (network; Reviewing stage only)"
	@echo "  quality-crap-test    Test the CRAP collector itself"
	@echo "  quality-crap         Collect coverage and score every function; fails at CRAP >= 30"
	@echo "                       [OUTPUT=coverage/<new-directory>]"
	@echo "  quality-crap-report  Regenerate reports for a run: RUN=coverage/<existing-directory>"
	@echo ""
	@echo "Python checked: $(PY_DIRS)"
	@echo "Skills expected to ship code: $(CODE_SKILLS)"

setup:
	$(UV) sync --locked

# Fails, without installing or changing anything, unless .venv matches uv.lock.
env-check:
	@out=$$($(UV) sync --locked --check 2>&1) || { echo "$$out" >&2; \
		echo "error: .venv is missing or does not match uv.lock; run 'make setup'" >&2; exit 1; }

build: format-check lint test

test: env-check
ifneq ($(strip $(UNTESTED_SKILLS)),)
	@echo "error: test: $(strip $(UNTESTED_SKILLS)) has scripts/ but no tests/ directory" >&2; exit 1
endif
ifeq ($(strip $(SKILL_TEST_DIRS)),)
	@echo "note: test: no skill tests exist yet ($(CODE_SKILLS)); running tooling tests only"
endif
	$(UVRUN) pytest $(CRAP_TESTS) $(SKILL_TEST_DIRS)

lint: env-check
ifeq ($(strip $(SKILL_SRC_DIRS)),)
	@echo "note: lint: no skill scripts exist yet ($(CODE_SKILLS)); checking $(PY_DIRS)"
endif
	$(UVRUN) ruff check $(PY_DIRS)

static-analysis: env-check
ifeq ($(strip $(SKILL_SRC_DIRS)),)
	@echo "note: static-analysis: no skill scripts exist yet ($(CODE_SKILLS)); checking tooling only"
endif
	$(UVRUN) mypy --strict $(CRAP_SRC)
	$(UVRUN) mypy $(CRAP_DIR)
	$(foreach s,$(CODE_SKILLS),$(call typecheck_skill,$(s))) true
	$(UVRUN) bandit -q -r $(CRAP_SRC) $(SKILL_SRC_DIRS)

format: env-check
	$(UVRUN) ruff check --select I --fix $(PY_DIRS)
	$(UVRUN) ruff format $(PY_DIRS)

format-check: env-check
	$(UVRUN) ruff format --check $(PY_DIRS)

# Audits every locked dependency (all are development tools) against the PyPI
# advisory service. Needs network. Never upgrades or edits anything tracked.
dependency-audit: env-check
	@mkdir -p $(dir $(AUDIT_EXPORT))
	$(UV) export --locked --all-groups --no-emit-project --format requirements-txt \
		--output-file $(AUDIT_EXPORT) >/dev/null
	$(UVRUN) pip-audit --strict --disable-pip --require-hashes -r $(AUDIT_EXPORT)

quality-crap-test: env-check
	$(UVRUN) pytest $(CRAP_TESTS)

quality-crap: env-check
	PYTHONPATH=$(CRAP_DIR) $(UVRUN) python -m crap_tool collect \
		$(if $(OUTPUT),--output "$(OUTPUT)") $(if $(BASELINE),--baseline "$(BASELINE)")

quality-crap-report: env-check
	@test -n "$(RUN)" || { echo "error: quality-crap-report needs RUN=coverage/<existing-directory>" >&2; exit 1; }
	PYTHONPATH=$(CRAP_DIR) $(UVRUN) python -m crap_tool report --run "$(RUN)" \
		$(if $(BASELINE),--baseline "$(BASELINE)")
