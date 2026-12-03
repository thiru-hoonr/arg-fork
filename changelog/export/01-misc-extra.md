# misc-extra

**What went wrong:** the misc-node notebook (`codemap-tasks/misc-share/misc-share-fork.ipynb`) writes
into a copy of the graph:

- one `Misc` node per file that crg covers at 90% or more, with the file's leftover lines in
  `extra["segments"]` and the file's coverage in `extra["coverage_percent"]`;
- a flag on each File below 90%, in `extra["coverage"]`.

crg's JSON export drops `extra`, so `graph.json` showed a Misc node as `misc`, lines 1–453, with no
segments, and a flagged File with no flag:

```json
{"kind": "Misc", "qualified_name": ".../archive.controller.js::misc", "line_start": 1, "line_end": 453}
{"kind": "File", "qualified_name": ".../routes/lead.route.js", "line_start": 1, "line_end": 72}
```

**What this change does:** the export adds those keys, on those kinds only. `_misc_extra` reads
`segments` and `coverage_percent` from a `Misc` node and `coverage` from a `File`, skipping a key
the node does not have. Both export paths call it: the full export and the seeded
(neighbourhood) export, through `_node_payload`. No other key of `extra` is exported, and no
other kind changes, so a graph without the notebook's rows exports exactly as before.

```json
{"kind": "Misc", "qualified_name": ".../archive.controller.js::misc", "line_start": 1, "line_end": 453,
 "coverage_percent": 94.23,
 "segments": [{"category": "import", "line_start": 1, "line_end": 13},
              {"category": "export", "line_start": 439, "line_end": 453}]}
{"kind": "File", "qualified_name": ".../routes/lead.route.js",
 "coverage": {"flag": "below 90%", "percent": 2.22, "source": "misc-node"}}
```

**Code:** `code_review_graph/visualization.py` (`_MISC_EXTRA_KEYS`, `_misc_extra`, one call in
`_node_payload` and one in the full export)
**Tests:** `tests/test_export_misc_extra.py`

## Results

Measured 2026-12-03 on crm-prototype: `codemap-tasks/artifacts/crm-prototype-002` (built with this
branch) and the notebook's graph copy of it, both exported with `visualize --format json`.

| graph | nodes | Misc with segments | Files with the flag | other nodes with a new key |
|---|---:|---:|---:|---:|
| crm-prototype-002 (no notebook rows) | 683 | 0 | 0 | 0 |
| crm-prototype-002 + misc-node copy | 729 | 0 → 46 | 0 → 34 | 0 |

## History

- 2026-12-03: added, so the team can read the Misc nodes and coverage flags from `graph.json`.
