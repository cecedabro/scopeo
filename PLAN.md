# PLAN: Scopeo loop D, Dutch texts, seasons, filters and invite stats

Spec: SPEC.md section 1-5. Each task fills in functions of one file, as their docstrings say.

Rules for every task:
- Non-interactive: nobody reads questions. Make the edit, run the accept command, fix what fails, stop.
- Only change what the task names. Don't refactor, rename or move other code. Remove the TODO text you fill in.
- Never read a whole large file: `grep -n`, then `sed -n 'a,bp'`.
- Python standard library only; the data classes are in `app/clients/types.py` (do not edit).
- Do not touch tests, SPEC.md, AGENTS.md, Makefile, pyproject.toml, `docs/`, `migrations/`, or anything in `.agent-protected`.
- Never run a formatter on the whole repo. Format only your own file.

- [x] D01: In app/services/texts.py fill in `pick_language` as its docstring says
  accept: make task K="d01"
- [x] D02: In app/services/texts.py fill in `translate_label` as its docstring says
  accept: make task K="d02"
- [x] D03: In app/services/texts.py fill in `translate_action` as its docstring says
  accept: make task K="d03"
- [x] D04: In app/services/texts.py fill in `ui_text` as its docstring says
  accept: make task K="d04"
- [x] D05: In app/services/texts.py fill in `translate_eta` as its docstring says
  accept: make task K="d05"
- [x] D06: In app/services/texts.py fill in `translate_relative` as its docstring says
  accept: make task K="d06"
- [x] D07: In app/services/texts.py fill in `translate_summary` as its docstring says
  accept: make task K="d07"
- [x] D08: In app/services/seasons.py fill in `parse_seasons` as its docstring says
  accept: make task K="d08"
- [x] D09: In app/services/seasons.py fill in `season_text` as its docstring says
  accept: make task K="d09"
- [x] D10: In app/services/seasons.py fill in `seasons_body` as its docstring says
  accept: make task K="d10"
- [ ] D11: In app/services/seasons.py fill in `available_seasons` as its docstring says
  accept: make task K="d11"
- [ ] D12: In app/services/filters.py fill in `parse_kind` as its docstring says
  accept: make task K="d12"
- [ ] D13: In app/services/filters.py fill in `parse_flag` as its docstring says
  accept: make task K="d13"
- [ ] D14: In app/services/filters.py fill in `filter_results` as its docstring says
  accept: make task K="d14"
- [ ] D15: In app/services/filters.py fill in `dedupe_results` as its docstring says
  accept: make task K="d15"
- [ ] D16: In app/services/filters.py fill in `invite_stats` as its docstring says
  accept: make task K="d16"
