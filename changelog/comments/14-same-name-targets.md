# same-name-targets

**What crg does wrong:** when two nodes in a file share a name, the store renames the second one (`leads.js::handle:S<hash>`) and moves each File CONTAINS edge to the right node by the edge's line. A DOCUMENTS edge carried the comment's line, which matches neither node, so it always landed on the first one: the comment above the second `function handle()`, or above `export type X` after `export const X`, documented the wrong node.

**What this change does:** the DOCUMENTS edge carries the first line of the code it documents, and the store moves DOCUMENTS edges by that line exactly as it moves CONTAINS edges (`_LINE_OF_TARGET_KINDS`).

**Code:** `code_review_graph/parser.py` (`CodeParser._js_comments`), `code_review_graph/graph.py` (`_align_edge_with_collisions`)
**Tests:** `tests/test_comment_documents_same_name_nodes.py`

## Results

Measured 2026-11-28 on the 5 repos, graph built with changes 1–13 (before) and 1–14 (after), with `lab/notebooks/comments/same_name_check.py`. **to a shared name** is every DOCUMENTS edge whose target shares its name with another node in the same file; **wrong node** is one of those that lands on a same-name node other than the one on the line the reference links the comment to.

**DOCUMENTS edges to a shared name**

| repo | to a shared name | wrong node (before → after) |
|---|---:|---:|
| crm-prototype | 0 | 0 → 0 |
| nestjs-realworld-example-app | 0 | 0 → 0 |
| vue-element-admin | 0 | 0 → 0 |
| ghost | 99 | 42 → 1 |
| twenty | 7 | 3 → 0 |

ghost's 1 left is `koenig-lexical/src/components/ui/MultiSelectDropdown.tsx:101`: the code below the comment holds two callback parameters `item =>` on line 102, which crg makes into two same-name Functions starting on the same line, so the line cannot tell them apart and the store keeps the first `item` (line 91), as it does for CONTAINS. The callback-parameter rule on the rules branch removes those Functions.

Not changed by this change:

- Comment nodes, File CONTAINS Comment and the DOCUMENTS score: the same on all 5 repos (the score matches targets by name, which is why it never showed this bug).
- With fork/rules (not measured here) the Comment leftovers chat counted 81 wrong links in ghost and 7 in twenty, more because the file-level Constant rule adds `const X` / `type X` pairs.

## History

- 2026-11-28: added (SYN-F-616).
