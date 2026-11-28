"""Give a call with type arguments that tree-sitter misreads the CALLS edge of its twin.

tree-sitter-typescript misreads two shapes of call with type arguments, and crg finds no callee
name in what it reads, so the call gets no edge::

    await q<Row>(1);              // read as (await q)<Row>(1)       crg: no edge
    await (q<Row>(1));            // the twin: crg: CALLS q
    styled.div<Props>`color: red`;    // read as a parse error (a missing `!`)   crg: no edge
    styled.div<Props>(`color: red`);  // the twin: crg: CALLS div

The first shape comes after any prefix operator: ``await``, ``!``, ``-``, ``+``, ``~``,
``typeof``, ``void``, ``delete``. Parentheses change no call, and a tag runs as a function of its
template, so the twin runs the same calls and keeps every type. This rule writes the twin (each
misread call put in parentheses after its operators, and each misread template in parentheses)
and adds the call edges crg makes for it. Only TypeScript has type arguments.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import Edit, rewritten, twin_call_edges
from ._syntax import PREFIX_OPERATORS

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "type-argument-calls"

# The JavaScript grammar has no type arguments: `q < T > (1)` is two comparisons there.
_LANGUAGES = frozenset({"typescript", "tsx"})

_MISREAD_QUERY = """
(call_expression
  function: [(await_expression) (unary_expression)]
  type_arguments: (type_arguments)) @after_operator
(call_expression
  function: (non_null_expression (instantiation_expression type_arguments: (type_arguments)))
  arguments: (template_string) @template)
"""


class MisreadCalls(NamedTuple):
    """The calls tree-sitter misreads: after an operator, and the templates of tags with types."""

    after_operator: list[Node]
    templates: list[Node]


def add_misparsed_type_argument_calls(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add the call edges crg gives the twin of each call with type arguments it misreads."""
    if language not in _LANGUAGES:
        return nodes, edges
    misread = _misread_calls(parser, language, source)
    if not misread.after_operator and not misread.templates:
        return nodes, edges
    edits = [edit for call in misread.after_operator for edit in _call_in_parentheses(call)]
    edits += [edit for tag in misread.templates for edit in _in_parentheses(tag, tag)]
    twin = rewritten(source, edits)
    return nodes, edges + twin_call_edges(parser, language, nodes, edges, twin, RULE_NAME)


def _misread_calls(parser: CodeParser, language: str, source: bytes) -> MisreadCalls:
    """The calls in the file that tree-sitter misreads."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    captures = QueryCursor(_misread_query(ts_parser.language)).captures(root)
    return MisreadCalls(captures.get("after_operator", []), captures.get("template", []))


@functools.lru_cache(maxsize=None)
def _misread_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _MISREAD_QUERY)


def _call_in_parentheses(call: Node) -> list[Edit]:
    """The edits that put *call*, without its prefix operators, in parentheses."""
    callee = call.child_by_field_name("function")
    while callee.type in PREFIX_OPERATORS:  # `!await q<T>()`: the call starts after both
        callee = callee.children[-1]
    return _in_parentheses(callee, call)


def _in_parentheses(first: Node, last: Node) -> list[Edit]:
    """The edits that put the source from *first*'s start to *last*'s end in parentheses."""
    start, end = first.start_byte, last.end_byte
    return [Edit(start, start, b"("), Edit(end, end, b")")]
