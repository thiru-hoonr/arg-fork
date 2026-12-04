# same-name-and-line-endings

**What crg does wrong:** two Python mistakes that change 11 left.

- When two definitions in a file share a name, the store renames the second one (`cli.py::cli:S<hash>`). A Python comment's DOCUMENTS edge carried the comment's line and its `extra["enclosing"]` the plain name, so both always reached the first definition: the comment above the second `def cli()`, and every comment inside it, belonged to the first `cli`.
- On a Windows checkout (`core.autocrlf=true`) every line ends in `\r\n`. tree-sitter's Python comment keeps the `\r`, so a comment's `extra["text"]` ended in `\r` and a multi-line comment or docstring had `\r\n` between its lines.

**What this change does:**

- A Python DOCUMENTS edge carries the first line of the code it documents, as change 14 does for JavaScript, so the store moves it to the same-name node on that line (`_LINE_OF_TARGET_KINDS`).
- The store points a comment's `extra["enclosing"]` at the innermost same-name definition whose lines hold the comment (`GraphStore._aligned_enclosing`). This runs for every language's comments.
- A comment's text uses `\n` line breaks and no `\r`, whatever the file's line endings (`_comment_text`, shared by both languages).

**Code:** `code_review_graph/parser.py` (`_comment_text`, `_Documented`, `CodeParser._documentation_edges`), `code_review_graph/graph.py` (`GraphStore._aligned_enclosing`)
**Tests:** `tests/test_comment_edges_reach_same_name_definitions.py`, `tests/test_comment_text_line_endings.py`

## Results

Measured 2026-12-04 on a Windows checkout, on graphs built with changes 1–11 and 15–17: the six smaller repos rebuilt 2026-12-04 with this exact code; odoo built 2026-12-02 with this change's first form, which carried the target's line in `extra["target_line"]` instead of on the edge and gave the same numbers on the six rebuilt repos. JavaScript changes 11–14 do not touch Python files. **to a shared name** counts the Python comments whose DOCUMENTS target, or whose enclosing definition, shares its name with another definition in the same file; **renamed** is the part of them that reaches the second (renamed) definition. Before this change, every renamed one reached the first definition instead, so **renamed** is the number this change moved.

| repo | DOCUMENTS to a shared name | renamed | enclosing a shared name | renamed |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 0 | 0 | 0 | 0 |
| click | 91 | 40 | 215 | 51 |
| django-debug-toolbar | 36 | 0 | 60 | 2 |
| flask | 43 | 18 | 74 | 30 |
| requests | 18 | 7 | 85 | 33 |
| saleor | 89 | 13 | 318 | 32 |
| odoo | 357 | 44 | 1,992 | 156 |

The comment check (`lab/notebooks/python/crg-python-comment-check.ipynb`) compares each DOCUMENTS target's line with the reference's and finds no wrong target on any of the 7 repos (change 16 has the table). Comment and Docstring texts holding a `\r`: 0 on all 7 repos. The count before this change was not measured.

Not changed by this change:

- Which comments document something, and their roles: only the definition a link reaches changes.
- JavaScript DOCUMENTS edges: change 14 already moves them by line. A JavaScript comment's `extra["enclosing"]` now also reaches the right same-name definition; not measured on the JavaScript repos.

## History

- 2026-12-04: added.
