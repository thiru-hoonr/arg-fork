# Graph export

What crg's `visualize --format json` export (`graph.json`) carries, on top of crg 2.4.0. crg's export
builds each node from `node_to_dict`, which leaves out a node's `extra` (only `JsonPath` and
`YamlPath` keep a few keys). `node_to_dict` is shared with the MCP tools, so a change here touches
only the export path in `code_review_graph/visualization.py`, and MCP responses stay as they are.

| # | Change | Fixes | Added |
|---|---|---|---|
| 1 | [misc-extra](01-misc-extra.md) | a Misc node's segments and a file's coverage flag missing from graph.json | 2026-12-03 |
| 2 | [misc-link-names](02-misc-link-names.md) | the names a function reads from its file's Misc node missing from graph.json | 2026-12-03 |
