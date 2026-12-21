# PLAN: Scopeo loop B, helpers for the search and request pages

Spec: SPEC.md section 1-3. Each task fills in functions of one file, as their docstrings say.

Rules for every task:
- Non-interactive: nobody reads questions. Make the edit, run the accept command, fix what fails, stop.
- Only change what the task names. Don't refactor, rename or move other code. Remove the TODO text you fill in.
- Never read a whole large file: `grep -n`, then `sed -n 'a,bp'`.
- Python standard library only; the data classes are in `app/clients/types.py` (do not edit).
- Do not touch tests, SPEC.md, AGENTS.md, Makefile, pyproject.toml, `docs/`, `migrations/`, or anything in `.agent-protected`.
- Never run a formatter on the whole repo. Format only your own file.

- [x] B01: In app/services/inputs.py fill in `clean_query` as its docstring says
  accept: make task K="b01"
- [x] B02: In app/services/inputs.py fill in `parse_tmdb_id` as its docstring says
  accept: make task K="b02"
- [x] B03: In app/services/inputs.py fill in `parse_media_type` as its docstring says
  accept: make task K="b03"
- [x] B04: In app/clients/seerr_parse.py fill in `parse_title` as its docstring says
  accept: make task K="b04"
- [x] B05: In app/services/present.py fill in `relative_time` as its docstring says
  accept: make task K="b05"
- [x] B06: In app/services/present.py fill in `badge_class` as its docstring says
  accept: make task K="b06"
- [x] B07: In app/services/present.py fill in `result_action` as its docstring says
  accept: make task K="b07"
- [x] B08: In app/services/present.py fill in `summary_line` as its docstring says
  accept: make task K="b08"
- [x] B09: In app/services/present.py fill in `bar_text` as its docstring says
  accept: make task K="b09"
- [ ] B10: In app/services/present.py fill in `page_slice` as its docstring says (the last one: it also switches on the page tests, run `make check` fully)
  accept: make task K="b10"
