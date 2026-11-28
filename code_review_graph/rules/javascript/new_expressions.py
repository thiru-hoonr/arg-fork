"""Give ``new Foo()`` the CALLS edge crg gives ``Foo()``.

crg lists tree-sitter's ``new_expression`` among the JavaScript call syntax, but it reads a
callee's name from the call's first child, and in a ``new_expression`` that child is the ``new``
keyword, so the construction gets no edge::

    throw new NotFoundError(id);   // crg: no edge   fork: CALLS NotFoundError, line 1
    throw NotFoundError(id);       // crg: CALLS NotFoundError, line 1 (the twin)

A construction runs the class's constructor as a call runs a function. This rule writes the twin
(the file with each ``new`` blanked out, and ``()`` added where ``new Foo`` has none) and adds the
call edges crg makes for it: crg's own reader makes them, so the target is resolved as crg
resolves any call (a same-file class, an import, or the bare name for a built-in such as
``Date``), and a construction in a test gets its TESTED_BY edge.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from tree_sitter import Query, QueryCursor

from ._edges import Edit, rewritten, twin_call_edges

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "new-expression-calls"

_NEW_QUERY = "(new_expression) @new"


def add_new_expression_calls(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add the call edges crg gives the ``Foo()`` twin of each ``new Foo()``."""
    constructions = _constructions(parser, language, source)
    if not constructions:
        return nodes, edges
    twin = rewritten(source, [edit for new in constructions for edit in _as_call(new)])
    return nodes, edges + twin_call_edges(parser, language, nodes, edges, twin, RULE_NAME)


def _constructions(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """Every ``new`` expression in the file."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    return QueryCursor(_new_query(ts_parser.language)).captures(root).get("new", [])


@functools.lru_cache(maxsize=None)
def _new_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _NEW_QUERY)


def _as_call(new: Node) -> list[Edit]:
    """The edits that turn *new* into its call twin: ``new`` blanked, ``()`` added if missing."""
    keyword = new.children[0]  # tree-sitter has no field for it; the `new` token comes first
    blank = b" " * (keyword.end_byte - keyword.start_byte)
    edits = [Edit(keyword.start_byte, keyword.end_byte, blank)]
    if new.child_by_field_name("arguments") is None:  # `new Foo` runs Foo with no arguments
        end = new.end_byte
        edits.append(Edit(end, end, b"()"))
    return edits

