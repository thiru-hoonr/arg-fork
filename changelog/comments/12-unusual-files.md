# unusual-files

**What crg does wrong:** nothing pins what the comment pass does on unusual or broken files.

**What this change does:** adds `tests/test_js_comment_nodes_on_unusual_files.py`, 14 cases with the comments and DOCUMENTS edges each must give: empty file, only a comment, no final newline, Windows line endings, byte order mark, shebang, invalid UTF-8, syntax error, unclosed `/*`, `//` inside a template string, `//` inside a regex, 2,000 levels of nesting, a 5 MB comment, a decorator at the end of the file. Tests only; no code changes.

**Code:** none
**Tests:** `tests/test_js_comment_nodes_on_unusual_files.py`

## Results

Tests only: the graph is the same as after change 11 on all 5 repos (the code is byte-for-byte the same).

## History

- 2026-11-26: added (SYN-F-616).
