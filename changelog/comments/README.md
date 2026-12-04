# JavaScript and TypeScript comments

Every comment in a `javascript`, `typescript` or `tsx` file becomes a `Comment` node, on top of
crg 2.4.0: the file CONTAINS it, and a comment on its own line DOCUMENTS the function or class
below it. The comment pass runs at the end of `CodeParser._extract_bytes`; if it fails, the file
keeps crg's own nodes and edges and a warning is logged. Finding: SYN-F-616.

Results compare crg with the reference parser (`code-graph-rnd/js-ref`, TypeScript compiler) on
crm-prototype, nestjs-realworld-example-app, vue-element-admin, ghost and twenty. A count is
right / missed / invented; score = right ÷ (right + missed + invented).

Change 11 does the same for Python: `#` comments become Comment nodes and docstrings Docstring
nodes, compared with `code-graph-rnd/py-ref/comments.py` (CPython `tokenize` and `ast`) on
fastapi-realworld-example-app and saleor.

| # | Change | Fixes | Added |
|---|---|---|---|
| 1 | [comment-nodes](01-comment-nodes.md) | comments dropped | 2026-11-26 |
| 2 | [full-text](02-full-text.md) | comment text missing | 2026-11-26 |
| 3 | [line-comment-runs](03-line-comment-runs.md) | one node per `//` line | 2026-11-26 |
| 4 | [file-contains-comments](04-file-contains-comments.md) | comments belong to nothing | 2026-11-26 |
| 5 | [comment-documents-code-below](05-comment-documents-code-below.md) | comments linked to no code | 2026-11-26 |
| 6 | [end-of-line-comments](06-end-of-line-comments.md) | end-of-line comments documenting the next line | 2026-11-26 |
| 7 | [comments-above-decorators](07-comments-above-decorators.md) | comments above decorators linked to nothing | 2026-11-26 |
| 8 | [comments-above-overloads](08-comments-above-overloads.md) | comments above TypeScript overloads linked to nothing | 2026-11-26 |
| 9 | [whole-declaration](09-whole-declaration.md) | comments linked to a callback inside a decorator | 2026-11-26 |
| 10 | [comments-among-class-decorators](10-comments-among-class-decorators.md) | comments between a class's decorators linked to nothing | 2026-11-26 |
| 11 | [python-comments](11-python-comments.md) | Python comments and docstrings dropped | 2026-11-30 |
| 11 | [byte-order-mark](11-byte-order-mark.md) | first comment of a file with a byte order mark linked to nothing | 2026-11-26 |
| 12 | [unusual-files](12-unusual-files.md) | no tests for broken files | 2026-11-26 |
| 13 | [jsdoc-on-variable-functions](13-jsdoc-on-variable-functions.md) | JSDoc dropped for arrow and variable functions | 2026-11-26 |
| 14 | [same-name-targets](14-same-name-targets.md) | comments on the second of two same-name nodes linked to the first | 2026-11-28 |
| 15 | [same-name-and-line-endings](15-same-name-and-line-endings.md) | Python comments linked to, or placed in, the first of two same-name definitions; `\r` in comment text | 2026-12-04 |
| 16 | [comment-roles](16-comment-roles.md) | split license headers, directives after prose, and notes that parse taken for commented-out code | 2026-12-02 |
| 17 | [impact-walks-code](17-impact-walks-code.md) | comments filling the impact radius and cutting the changed functions | 2026-12-04 |
