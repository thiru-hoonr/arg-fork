# byte-order-mark

**What crg does wrong:** a file that starts with a UTF-8 byte order mark has 3 invisible bytes before its first comment, so the comment looks like an end-of-line comment and documents nothing.

**What this change does:** the byte order mark is ignored when checking what sits before a comment on its line.

**Code:** `code_review_graph/parser.py` (section "JavaScript / TypeScript comments")
**Tests:** `tests/test_js_comment_nodes.py`

## Results

Measured 2026-11-26 with changes 1–11 on crg 2.4.0, compared with the reference parser. **expected** is what the reference finds; **right** is what crg finds that the reference also finds; **missed** is what crg does not find; **invented** is what crg finds that the reference does not. **before** is the graph without this change, **after** with it.

No count moves: none of the JavaScript or TypeScript files in the 5 repos starts with a byte order mark (checked 2026-11-26 on the first 3 bytes of every .js, .jsx, .ts, .tsx, .mjs and .cjs file outside node_modules). The case was found by the unusual-file tests of change 12; editors on Windows can save files this way.

Not changed by this change:

- Comment nodes: unchanged on all 5 repos.
- File CONTAINS Comment edges: unchanged on all 5 repos.
- Comment DOCUMENTS code edges: unchanged on all 5 repos.

## History

- 2026-11-26: added (SYN-F-616).
