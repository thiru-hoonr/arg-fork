"""Keep only the File node of a minified bundle, as crg keeps none of the same bundle as `.min.js`.

crg skips ``vendor.min.js`` before parsing it (``"*.min.js"`` in ``DEFAULT_IGNORE_PATTERNS``), but
the same bytes committed as ``.yarn/releases/yarn-4.18.1.cjs`` or ``seed-project/index.mjs`` are
parsed like source: a minifier's one-letter helpers become thousands of Functions, Classes and
CALLS edges, for example ``function t`` and ``Lr.parse``. This rule makes such a file give the
``.min.js`` graph: nothing from inside it. It keeps the File node, because crg stores the file's
hash on it and an incremental update needs that hash to see whether the file changed. The File
node says why its contents are gone (``extra["skipped_reason"]``), so the run report counts the
file as skipped, as it counts a ``.min.js``.

The rule runs last in ``RULES``: the other rules read the source again and add Functions and edges
(``{ key: function () {…} }`` gains a Function), and a bundle must lose those as well.

A file is a bundle when one line starts at least ``_FUNCTIONS_ON_ONE_LINE`` functions in the
syntax tree. Long lines alone do not make a bundle: a locale table, an SVG icon or a test fixture
has long lines of strings and no functions on them.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from typing import TYPE_CHECKING

from ._syntax import FUNCTION_SYNTAX

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "minified-bundles"
# Set on the File node the rule keeps, as ``extra["skipped_reason"]``: the run report counts the
# file as skipped for this reason, as it counts a ``.min.js`` skipped by an ignore pattern.
SKIPPED_REASON = "minified_bundle"

# On the five measured repositories (48,109 JavaScript and TypeScript files) a line of source
# starts at most 12 functions (a UMD preamble); a line of a minified bundle starts at least 600.
_FUNCTIONS_ON_ONE_LINE = 100
# The shortest function syntax is three bytes when arrows nest (`a=>b=>c`: two functions in
# `a=>b=>`), so a line that starts `_FUNCTIONS_ON_ONE_LINE` functions is at least this long.
_SHORTEST_FUNCTION_BYTES = 3
_SHORTEST_BUNDLE_LINE = _FUNCTIONS_ON_ONE_LINE * _SHORTEST_FUNCTION_BYTES


def drop_minified_bundle_contents(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Reduce a minified bundle to its File node; leave every other file as crg parsed it."""
    if _longest_line(source) < _SHORTEST_BUNDLE_LINE:
        return nodes, edges  # no line is long enough to hold a bundle: skip the second parse
    root = parser._get_parser(language).parse(source).root_node
    if _most_functions_on_one_line(root) < _FUNCTIONS_ON_ONE_LINE:
        return nodes, edges
    file_nodes = [
        dataclasses.replace(
            node, extra={**node.extra, "fork_rule": RULE_NAME, "skipped_reason": SKIPPED_REASON}
        )
        for node in nodes
        if node.kind == "File"
    ]
    return file_nodes, []


def _longest_line(source: bytes) -> int:
    """The length in bytes of the longest line of *source*."""
    return max(len(line) for line in source.split(b"\n"))


def _most_functions_on_one_line(root: Node) -> int:
    """The largest number of functions whose syntax starts on one line of the file."""
    starts: Counter[int] = Counter()
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type in FUNCTION_SYNTAX:
            starts[node.start_point[0]] += 1
        pending.extend(node.children)
    return max(starts.values(), default=0)
