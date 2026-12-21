SHELL := bash
RUN ?= uv run --extra dev
.PHONY: setup check task test

setup:
	uv sync --extra dev

# The judge. Must pass after every task. Step tests of tasks that PLAN.md still lists as open are skipped.
check:
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) pytest -q

# Run the step tests of one task (all step tests count, open or not): make task K="a01"
task:
	TASKS=all $(RUN) pytest -q tests -k "$(K)"

test:
	TASKS=all $(RUN) pytest -q
