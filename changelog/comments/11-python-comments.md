# python-comments

**What crg does wrong:** in a Python file, comments and docstrings are dropped: `# Loads a lead.` above `def load()` and the `"""Load the lead."""` inside it make no node, and nothing links them to `load`. crg keeps only a short docstring summary in the function's `extra["docstring"]`.

**What this change does:** every Python `#` comment is a Comment node and every docstring a Docstring node (`docstring@<line>:<column>`), with the same fields as the JavaScript comments, and the file CONTAINS each one. The JavaScript rules carry over (changes 1–7 and 10), with these Python rules:

- own-line `#` comments on consecutive lines are one comment only when they share an indentation;
- `extra["role"]` is `doc`, `directive` (shebang, encoding line, `# noqa`, `# type:`, `# pylint:`, `# fmt:`, semgrep markers, …), `license` (the file's first comment, above all code, naming a license or copyright) or `commented-out code` (text that parses as a Python statement). A directive never merges with the comments around it. Only `doc` comments document anything;
- a doc comment DOCUMENTS the def or class on the next statement when it is written at the comment's indentation (Python has no braces), or the decorated def whose decorators it sits between;
- a comment inside an expression, such as a decorator's arguments, a list or a call, documents nothing;
- a module-level doc comment that documents no code DOCUMENTS the file. A comment above an UPPER_CASE constant documents nothing, because constants are not nodes yet;
- a docstring DOCUMENTS the def or class it opens, or the file for a module docstring. f-strings and bytes are not docstrings, as in Python.

The span lookup at the end of `_documented_code_node` is now `_code_node_spanning`, shared by both languages.

**Code:** `code_review_graph/parser.py` (section "Python comments and docstrings", and `CodeParser._python_comments`)
**Tests:** `tests/test_python_comment_nodes.py`

## Results

Measured 2026-11-27 with changes 1–11 on crg 2.4.0, compared with the Python reference parser `code-graph-rnd/py-ref/comments.py` (CPython `tokenize` and `ast`; its rules and examples are in `py-ref/comments.md`). **expected** is what the reference finds; **right** is what crg finds that the reference also finds; **missed** is what crg does not find; **invented** is what crg finds that the reference does not. **before** is the graph without this change, **after** with it.

**Comment nodes** (with the same role: also 34 and 37,263 right)

| repo | expected | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 34 | 0 → 34 | 34 → 0 | 0 → 0 |
| saleor | 37,263 | 0 → 37,263 | 37,263 → 0 | 0 → 0 |

**Docstring nodes**

| repo | expected | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 2 | 0 → 2 | 2 → 0 | 0 → 0 |
| saleor | 1,969 | 0 → 1,969 | 1,969 → 0 | 0 → 0 |

**Comment DOCUMENTS code or file edges** (not counted: comments that document a constant, 1 on fastapi and 228 on saleor)

| repo | expected | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| saleor | 1,637 | 0 → 1,637 | 1,637 → 0 | 0 → 0 |

**Docstring DOCUMENTS code or file edges**

| repo | expected | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 2 | 0 → 2 | 2 → 0 | 0 → 0 |
| saleor | 1,969 | 0 → 1,969 | 1,969 → 0 | 0 → 0 |

**File CONTAINS Comment and Docstring edges:** 36 of 36 on fastapi-realworld-example-app, read from its built graph. saleor was compared on parser output, not a built graph.

Not changed by this change:

- JavaScript and TypeScript comments: `tests/test_js_comment_nodes.py` passes as before. Its test of "a language without comments" now uses Go, since Python has comments.
- crg's own Python nodes and edges: the same with and without this change (`test_the_pass_adds_nodes_and_edges_and_changes_nothing_else`).

Known problem: `tests/test_token_budget.py::test_default_args_stay_in_budget[get_impact_radius_tool]` fails with this change (20,598 tokens, budget 12,000). `get_impact_radius` lists a changed file's nodes up to 100 nodes and 150 edges, and comment nodes now fill those caps ahead of the file's functions. JavaScript comments do the same on JavaScript files. Fixed by change 17 (impact-walks-code).

## History

- 2026-11-30: added.
- 2026-12-04: the known problem is fixed by change 17.
