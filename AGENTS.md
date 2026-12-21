# AGENTS.md: contract for the coding agent

Read this first, every task. Then the task's function docstring and the test file it names.
You are a local model working one small task at a time with nobody to ask.

## What this builds
Scopeo: a small FastAPI website where family request movies through Seerr and see how far they have
downloaded. You only fill in small pure functions. The human wrote everything else (routes, templates,
database, security).

## How you are judged
After you stop, the harness runs the task's `accept:` command and then `make check`. The task counts as
done only if both pass. Run both yourself before you stop and fix what fails.

## Rules
- Non-interactive: never ask a question or offer options. Make the edit, run the accept command, fix what
  fails, stop.
- Only change what the task names: replace `raise NotImplementedError` and the `TODO (task Xnn)` text in
  the docstring of the functions the task lists. Keep names, signatures and imports. Do not refactor.
- Never read a whole large file: `grep -n`, then `sed -n 'a,bp'`.
- Python 3.12, standard library only. No new dependencies.
- Never touch tests, SPEC.md, PLAN.md, AGENTS.md or anything in `.agent-protected`. Do not run
  `ruff format .` or `make fmt` on the whole repo: format only the file you changed
  (`uv run --extra dev ruff format app/services/progress.py`).
- Stay inside the repo; scratch files go in `.agent/tmp/`.
- After each task append 3 lines to PROGRESS.md: what you changed, where, anything the next task must know.

## Commands
- `make task K="a01"`: the step tests of one task (use the task id lower-case).
- `make check`: ruff + all tests that should pass now. Must pass after every task.
