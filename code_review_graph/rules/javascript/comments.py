"""Store the file's comments as Comment nodes, linked to the nodes the other rules leave.

The comment pass (SYN-F-616: a Comment node per comment, File CONTAINS it, it DOCUMENTS the code
below it and records its ``enclosing`` node) reads the nodes it links to. Run on crg's nodes,
before the other rules, it describes a graph the rules then change (SYN-F-657)::

    ids.map(
      // Loads one lead.
      id => load(id),       // crg: Function id, documented; callback-parameters removes it
    );
    const api = {
      // Saves a lead.
      save: (lead) => {},   // object-property-functions adds Function save: not documented
    };

Run as a rule after the rules that remove and add nodes, the comment above ``id => …`` documents
nothing, as above its twin ``(id) => …``, and ``save`` is documented as the shorthand ``save() {}``
is. The rule runs before ``minified-bundles``, so a bundle keeps no comments.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "comments"


def add_comment_nodes(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add a Comment node per comment, with its CONTAINS and DOCUMENTS edges, to the file."""
    # crg makes a File node for every parsed file; its path is the source of the CONTAINS edges.
    file_path = next(node.file_path for node in nodes if node.kind == "File")
    root = parser._get_parser(language).parse(source).root_node
    comment_nodes, comment_edges = parser._js_comments(root, source, file_path, language, nodes)
    tagged_nodes = [
        dataclasses.replace(node, extra={**node.extra, "fork_rule": RULE_NAME})
        for node in comment_nodes
    ]
    tagged_edges = [
        dataclasses.replace(edge, extra={**edge.extra, "fork_rule": RULE_NAME})
        for edge in comment_edges
    ]
    return [*nodes, *tagged_nodes], [*edges, *tagged_edges]
