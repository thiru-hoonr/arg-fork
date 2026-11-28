"""Store a function named like a test, outside a test file, as the Function it is.

crg calls a function a test when its name matches ``^Test``, ``^test_`` or ``_test$``, the
conventions of Go, Java and Python. No JavaScript runner finds tests by name, so in
``emails/test-email.tsx`` the component ``export const TestEmail = () => render()`` is stored as a
Test, with a TESTED_BY edge back from ``render``. Named ``Email``, the same component is a Function
with no TESTED_BY edges. Outside a test file this rule makes the test-like name give that graph.
In a test file a ``Test…`` helper is left as crg stores it: whether it counts is not yet decided.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "test-named-functions"


def store_test_named_functions_as_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Make each Test in a file that is not a test file a Function, with no TESTED_BY edges.

    Outside a test file crg makes no test blocks, and a JavaScript decorator never makes a test, so
    every Test there is a function crg named a test by its name alone.
    """
    if parser._is_test_path(nodes[0].file_path):  # every node carries the file's path
        return nodes, edges
    functions = [_as_function(node) if node.kind == "Test" else node for node in nodes]
    # crg adds a TESTED_BY edge for each call a Test makes, so here every one comes from a Test
    # that is now a Function, whose calls have none.
    return functions, [edge for edge in edges if edge.kind != "TESTED_BY"]


def _as_function(test: NodeInfo) -> NodeInfo:
    """*test* as the Function crg stores for a function its name does not make a test."""
    return dataclasses.replace(
        test, kind="Function", is_test=False, extra={**test.extra, "fork_rule": RULE_NAME}
    )
