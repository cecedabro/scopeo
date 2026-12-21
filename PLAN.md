# PLAN: Scopeo loop A, the pure helpers

Spec: SPEC.md section 1-2. Each task fills in functions of one file, as their docstrings say.

Rules for every task:
- Non-interactive: nobody reads questions. Make the edit, run the accept command, fix what fails, stop.
- Only change what the task names. Don't refactor, rename or move other code. Remove the TODO text you fill in.
- Never read a whole large file: `grep -n`, then `sed -n 'a,bp'`.
- Python standard library only; the data classes are in `app/clients/types.py` (do not edit).
- Do not touch tests, SPEC.md, AGENTS.md, Makefile, pyproject.toml, `docs/`, `migrations/`, or anything in `.agent-protected`.
- Never run a formatter on the whole repo. Format only your own file.

- [x] A01: In app/clients/seerr_parse.py fill in `parse_search` as its docstring says
  accept: make task K="a01"
- [x] A02: In app/clients/seerr_parse.py fill in `parse_request` as its docstring says
  accept: make task K="a02"
- [x] A03: In app/clients/seerr_parse.py fill in `request_body` as its docstring says
  accept: make task K="a03"
- [x] A04: In app/services/progress.py fill in `percent` as its docstring says
  accept: make task K="a04"
- [ ] A05: In app/services/progress.py fill in `download_state` as its docstring says
  accept: make task K="a05"
- [ ] A06: In app/services/progress.py fill in `pick_download` as its docstring says
  accept: make task K="a06"
- [ ] A07: In app/services/progress.py fill in `eta_text` as its docstring says
  accept: make task K="a07"
- [ ] A08: In app/services/progress.py fill in `human_size` as its docstring says
  accept: make task K="a08"
- [ ] A09: In app/services/labels.py fill in `request_label` as its docstring says
  accept: make task K="a09"
- [ ] A10: In app/services/labels.py fill in `merge_rows` as its docstring says (uses the functions of A04-A09)
  accept: make task K="a10"
