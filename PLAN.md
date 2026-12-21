# PLAN: Scopeo loop C, series totals and admin text helpers

Spec: SPEC.md section 1-4. Each task fills in functions of one file, as their docstrings say.

Rules for every task:
- Non-interactive: nobody reads questions. Make the edit, run the accept command, fix what fails, stop.
- Only change what the task names. Don't refactor, rename or move other code. Remove the TODO text you fill in.
- Never read a whole large file: `grep -n`, then `sed -n 'a,bp'`.
- Python standard library only; the data classes are in `app/clients/types.py` (do not edit).
- Do not touch tests, SPEC.md, AGENTS.md, Makefile, pyproject.toml, `docs/`, `migrations/`, or anything in `.agent-protected`.
- Never run a formatter on the whole repo. Format only your own file.

- [x] C01: In app/services/series.py fill in `time_to_seconds` as its docstring says
  accept: make task K="c01"
- [x] C02: In app/services/series.py fill in `combine_downloads` as its docstring says
  accept: make task K="c02"
- [x] C03: In app/services/series.py fill in `download_note` as its docstring says
  accept: make task K="c03"
- [ ] C04: In app/services/cliformat.py fill in `format_table` as its docstring says
  accept: make task K="c04"
- [ ] C05: In app/services/cliformat.py fill in `expires_text` as its docstring says
  accept: make task K="c05"
- [ ] C06: In app/services/cliformat.py fill in `short_label` as its docstring says
  accept: make task K="c06"
- [ ] C07: In app/services/cliformat.py fill in `invite_message` as its docstring says
  accept: make task K="c07"
