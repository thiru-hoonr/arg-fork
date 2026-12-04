# comment-roles

**What crg does wrong:** change 11's role rules mislabel Python comments in three ways, found by hand-labelling comments from odoo and saleor.

- A license header split by blank lines is one license plus ordinary comments, and a module description below a license is swallowed into it when it shares the block.
- A tool directive counts only at the start of a comment: `# not typed # noqa` is a doc comment.
- Any comment whose text parses as Python is commented-out code, so notes that happen to parse lose their documentation role: `# import shipments` (a note above the shipment branch), `# return products` (a step heading in a test), `"key": "ab",  # min_length=3` (why the value is invalid).

**What this change does:** the role rules follow the reviewed rulings, applied the same way in the reference `code-graph-rnd/py-ref/comments.py` (its `comments.md` has the examples). They replace change 11's license and commented-out code rules.

- **license:** the first non-directive comment above the file's first statement is the license header when it names a license (`licence`/`license`, copyright, SPDX, GNU, GPL, LGPL, AGPL, MIT, Apache, "all rights reserved"). Comment blocks below it, still above the first statement, join it across blank lines while each names a license itself. A directive among them stays a directive, and the license goes on after it. The first block without license words ends the license and is an ordinary comment, so it documents the file or the code below it.
- **directive:** a tool marker counts after any `#` of the comment: `# not typed # noqa`.
- **commented-out code** needs three things:
  - the text parses as Python, a lone `if retry:` with a placeholder body;
  - a code signal: an assignment, a block keyword with `:`, `return`, `raise`, `assert`, `del`, `yield`, `await`, `pass`, `break`, `continue`, an annotated assignment with a value, or a call written `name(`;
  - a name that exists where the comment sits. A name it reads must be visible there or a builtin; a name it assigns must be visible there. Visible names are the module's, the innermost def or class's, and those of the defs around it (not of classes), plus `self` and `cls` anywhere in a class. Names come from parameters, assignment, `for`, `with ... as`, `except ... as` and walrus targets, imports and def or class names. A lambda or comprehension keeps its names to itself.

  An import of a real module is code on its own: a `from` import, a dotted name, a standard-library module, or a module of the repository (`git ls-files *.py *.pyw`).
- **maybe code** (new role): the text has a code signal but uses no name at all, so there is nothing to check: `# pass`, `# return 1`. Like commented-out code, it documents nothing.
- A doc comment with one example line inside it (`# e.g. x = compute(y)`) stays doc. The reference flags it `example_code`; crg keeps no flag.

**Code:** `code_review_graph/parser.py` (section "Python comments and docstrings": `_py_license_runs`, `_py_comment_role`, `_py_code_kind`, `_py_visible_names`, `_py_repo_modules`, and `CodeParser._python_comments`)
**Tests:** `tests/test_python_license_header_spans_blank_lines.py`, `tests/test_python_directive_after_prose_is_a_directive.py`, `tests/test_python_commented_out_code_needs_a_signal_and_a_known_name.py`, `tests/test_python_comment_nodes.py`

## Results

Measured on 7 repos, compared with the reference parser after the same rule change: the six smaller repos rebuilt 2026-12-04 with changes 1–11 and 15–17, odoo built 2026-12-02 with change 15's first form (same results on the six rebuilt repos). Every comment and docstring is found with the same lines, text and role, and every scored DOCUMENTS edge reaches the reference's target (**not scored:** comments that document a constant, since constants are not nodes).

| repo | comments | docstrings | links right | not scored |
|---|---:|---:|---:|---:|
| fastapi-realworld-example-app | 34 | 2 | 35 | 1 |
| click | 848 | 651 | 1,480 | 19 |
| django-debug-toolbar | 509 | 312 | 806 | 15 |
| flask | 519 | 304 | 822 | 1 |
| requests | 636 | 311 | 941 | 6 |
| saleor | 37,263 | 1,969 | 39,004 | 228 |
| odoo | 64,617 | 20,393 | 84,578 | 432 |

**Comment roles** (before → after; before is the graph built 2026-12-01 with changes 1–11 and change 15's first form)

| repo | doc | directive | license | commented-out code | maybe code | comments |
|---|---|---|---|---|---|---|
| fastapi-realworld-example-app | 5 → 5 | 29 → 29 | 0 → 0 | 0 → 0 | 0 | 34 → 34 |
| click | 795 → 797 | 50 → 50 | 0 → 0 | 3 → 1 | 0 | 848 → 848 |
| django-debug-toolbar | 500 → 500 | 9 → 9 | 0 → 0 | 0 → 0 | 0 | 509 → 509 |
| flask | 385 → 385 | 132 → 132 | 1 → 1 | 1 → 1 | 0 | 519 → 519 |
| requests | 572 → 572 | 64 → 64 | 0 → 0 | 0 → 0 | 0 | 636 → 636 |
| saleor | 36,319 → 36,312 | 932 → 943 | 0 → 0 | 12 → 8 | 0 | 37,263 → 37,263 |
| odoo | 54,874 → 54,929 | 3,265 → 3,272 | 6,295 → 6,295 | 199 → 119 | 2 | 64,633 → 64,617 |

odoo has 16 fewer comments because license blocks split by blank lines are now one license comment.

50 hard comments from odoo and saleor were labelled by hand (`lab/output/comment-labelling/odoo-saleor-tricky-new-rules.xlsx`). crg's role agrees with 49 of the 50 labels, and so does the reference's.

Not changed by this change:

- Comment and Docstring nodes, their lines and text, other than the license merges above.
- JavaScript comments: `tests/test_js_comment_nodes.py` passes as before.

## History

- 2026-12-02: added.
