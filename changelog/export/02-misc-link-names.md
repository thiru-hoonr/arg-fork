# misc-link-names

**What went wrong:** the misc-node notebook (`codemap-tasks/misc-share/misc-share-fork.ipynb`) links
each function that reads a name its file's import or setup lines bind to the file's `Misc` node,
with a `REFERENCES` edge whose `extra` is `{"source": "misc-node", "names": [...]}`. crg's export
builds each edge with `edge_to_dict`, which keeps only the ambiguous and unresolved targets from
`extra`, so `graph.json` showed the link without what the function reads:

```json
{"kind": "REFERENCES", "source": ".../archive.controller.js::getAllArchivedLeads",
 "target": ".../archive.controller.js::misc", "line": 18}
```

**What this change does:** the export builds each edge with `_edge_payload`: crg's `edge_to_dict`,
plus `names` on a `REFERENCES` edge whose `extra["source"]` is `misc-node`. crg writes
`REFERENCES` edges of its own, and the source tells the notebook's apart. Both export paths use
it: the full export and the seeded (neighbourhood) export. `edge_to_dict` is shared with the MCP
tools and is unchanged, so MCP responses stay as they are.

```json
{"kind": "REFERENCES", "source": ".../archive.controller.js::getAllArchivedLeads",
 "target": ".../archive.controller.js::misc", "line": 18,
 "names": ["ERROR_CODES", "getArchivedLeads", "setResponseBody"]}
```

**Code:** `code_review_graph/visualization.py` (`_MISC_LINK_KIND`, `_MISC_SOURCE`, `_edge_payload`,
used in `_read_edges_touching_nodes` and `export_graph_data`)
**Tests:** `tests/test_export_misc_link_names.py`

## Results

Measured 2026-12-03 on crm-prototype: the notebook's graph copy of
`codemap-tasks/artifacts/crm-prototype-002`, with its function links, exported with
`visualize --format json`.

| edges | links to Misc | links with names | other edges with names |
|---:|---:|---:|---:|
| 1,667 | 146 | 0 → 146 | 0 |

## History

- 2026-12-03: added, so `graph.json` shows what each function reads from its file's Misc node.
