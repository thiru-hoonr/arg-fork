# impact-walks-code

**What crg does wrong:** the impact radius (`get_impact_radius_tool`, and `get_review_context` and `detect-changes --details`, which share its walk) treats Comment and Docstring nodes as code.

- Every node of a changed file starts the walk, comments included. The answer lists at most 100 changed nodes and 150 edges, so in a well-commented file the comments and the file's CONTAINS edges to them fill both lists, and the file's functions and CALLS edges are cut.
- DOCUMENTS has no impact direction, so it gets the default, "source depends on target": the walk steps back from every impacted function to its docstring and reports the docstring as impacted.

This made `tests/test_token_budget.py::test_default_args_stay_in_budget[get_impact_radius_tool]` fail since change 11 (20,598 tokens, budget 12,000). A JavaScript file has the same problem since change 4; the budget test has no JavaScript file.

**What this change does:** comments and docstrings are neither changed nor impacted.

- A changed file's Comment and Docstring nodes do not start the walk (`GraphStore._impact_seed_qns`).
- DOCUMENTS is never walked: `IMPACT_EDGE_DIRECTIONS["DOCUMENTS"]` is `IMPACT_DIRECTION_NONE`, like CONTAINS.
- The SQL walk applies every registered direction, not only those of kinds with a weight: it read its rules from `IMPACT_EDGE_WEIGHTS` alone, so a direction for DOCUMENTS was silently ignored there, while the NetworkX walk applied it.

The graph is built exactly as before: these are read-time changes.

**Code:** `code_review_graph/graph.py` (`GraphStore._impact_seed_qns`, `GraphStore.get_impact_radius_sql`), `code_review_graph/constants.py` (`IMPACT_EDGE_DIRECTIONS`)
**Tests:** `tests/test_impact_radius_walks_code_not_comments.py` (Python and JavaScript, SQL and NetworkX walks), `tests/test_token_budget.py`

## Results

Measured 2026-12-04 on the token-budget test's fixture graph (6 packages, 864 functions, each with a docstring and 12 end-of-line comments). **before comments** is crg before change 11.

**The test's changed file** (`pkg5/mod11.py`, imported by nothing)

| | before comments | without this change | with it |
|---|---|---|---|
| tokens (budget 12,000) | 3,162 | 20,598 | 3,175 |
| changed nodes | 12 Function, File | 99 Comment, File (70 cut) | 12 Function, File |
| edges | 12 CONTAINS, 11 CALLS | 150 CONTAINS to comments (43 cut) | 12 CONTAINS, 11 CALLS |

The same file written in JavaScript costs 19,734 tokens without this change, with the same 99 Comment nodes and 150 CONTAINS edges.

**A widely called file** (`pkg0/mod0.py`): the whole walk, not only the 100 nodes shown

| | before comments | without this change | with it |
|---|---|---|---|
| code reached (Function, Test, File) | 338 | 338 | 338 |
| docstrings reached | 0 | 156 | 0 |

Not changed by this change:

- The graph: nodes and edges are stored as before, and the comment check's numbers do not move.
- The code the walk reaches: the same 338 nodes as before comments.
- Full test suite: the failures of this Windows checkout are the same with and without this change.

## History

- 2026-12-04: added (fixes the known problem of change 11).
