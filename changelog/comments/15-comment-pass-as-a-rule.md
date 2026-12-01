# comment-pass-as-a-rule

**What went wrong when the branches met:** the comment pass ran at the end of `_extract_bytes`, on crg's nodes, and the JavaScript rules changed those nodes afterwards. A comment above `ids.map(id => load(id))` kept a DOCUMENTS edge to the Function `id` that `callback-parameters` removes (an edge to a missing node), and the Functions and Constants the rules add (`{ save: (lead) => … }`, `const PAGE_SIZE = 50`) got no DOCUMENTS edge and were no comment's `enclosing` (SYN-F-657).

**What this change does:** the comment pass is a rule, `comments` (`add_comment_nodes`), placed in `RULES` after every rule that removes or adds nodes and before `minified-bundles`, so a bundle keeps no comments. `_extract_bytes` no longer calls it for JavaScript and TypeScript; it still runs the Python comment pass (python comments 1), since Python has no rules. A failing pass still leaves the file without comments and logs (`rules.apply` catches each rule). Comment nodes and their CONTAINS and DOCUMENTS edges carry `extra["fork_rule"] = "comments"`.

**Code:** `code_review_graph/rules/javascript/comments.py` (new), `code_review_graph/rules/javascript/__init__.py` (`RULES` order), `code_review_graph/parser.py` (JavaScript call removed from `_extract_bytes`), `code_review_graph/rules/__init__.py` (internals list)
**Tests:** `tests/test_comments_describe_the_rules_graph.py`; test inputs adjusted in `tests/test_js_comment_nodes.py`, `tests/test_js_comment_nodes_on_unusual_files.py` and the twin helpers of four rule tests (see History).

## Results

Measured 2026-12-01 on the 5 repos, rules 1–24 in both. Before = the merge this commit sits on (`0c2f1ad`, comment pass still in `_extract_bytes`), `lab/output/comments-rules25-before`; after = this commit, `lab/output/comments-rules25-after`. JavaScript and TypeScript comments only (Python files have Comment nodes too since python comments 1). DOCUMENTS scored with `measure_stages.score` (with file constants, no readonly fields), wrong node with `same_name_check.py`.

| repo | Comment nodes | File CONTAINS Comment | DOCUMENTS expected / right / missed / invented | wrong node |
|---|---:|---:|---:|---:|
| crm-prototype | 270 → 270 | 270 → 270 | 58 / 56 / 2 / 0 → 58 / 58 / 0 / 0 | 0 → 0 |
| nestjs-realworld-example-app | 5 → 5 | 5 → 5 | 0 → 0 | 0 → 0 |
| vue-element-admin | 258 → 258 | 258 → 258 | 67 / 55 / 12 / 0 → 67 / 67 / 0 / 0 | 0 → 0 |
| ghost | 37,538 → 37,538 | 37,538 → 37,538 | 11,979 / 9,220 / 2,759 / 1 → 11,979 / 11,896 / 83 / 1 | 0 → 0 |
| twenty | 11,504 → 11,504 | 11,504 → 11,504 | 4,286 / 2,938 / 1,348 / 0 → 4,286 / 4,284 / 2 / 0 | 0 → 0 |

- DOCUMENTS edges to a missing node (a Function a rule removed): crm-prototype 1 → 0, vue-element-admin 5 → 0, ghost 53 → 0, twenty 2 → 0.
- Comment nodes do not change: the bundle rule runs last in both, so the 19 comments inside minified bundles (ghost 2, twenty 17) are dropped either way.
- The DOCUMENTS edges gained go to nodes the rules add. ghost: file-level constants 2,060, object property functions 407, private class members 90, `useCallback` functions 77, each-table tests 42; edges to crg's own nodes are the same before and after (Function 6,833, Class 1,316, Test 1,070).

## History

- 2026-11-28: added (SYN-F-657, option 1 of SYN-F-616).
- 2026-12-01: rebuilt on `fork-rule-javascript` with rules 1–24 and the renamed comments branch (python comments 1 included), so it is javascript rule 25. Python's comment pass stays in `_extract_bytes`. Numbers measured again against the merge; the parse-time line of 2026-11-28 is dropped until it is measured again.
