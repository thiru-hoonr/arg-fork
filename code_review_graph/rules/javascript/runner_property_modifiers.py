"""Name a runner property with a modifier, ``test.describe.skip('x', fn)``, after the property.

For a callee that ends in a modifier (``only``, ``skip``, …) crg names the block after the
callee's first name, so Playwright's ``test.describe.skip('x', fn)`` on line 3 becomes
``test:x@L3``. Without the modifier, ``test.describe('x', fn)`` is ``describe:x@L3``: crg names a
plain callee after its last name. This rule gives the modified form the unmodified form's name.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from collections import defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import changed
from ._syntax import Lines, lines, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "modified-runner-properties"

# `{runners}` and `{modifiers}` are filled with crg's names when the query is compiled. The root
# is not checked: crg makes a block only when it is a runner, and the block is named after it.
_MODIFIED_RUNNER_PROPERTY_QUERY = """
(call_expression
  function: (member_expression
    object: (member_expression
      object: (identifier) @root
      property: (property_identifier) @runner)
    property: (property_identifier) @modifier)
  (#any-of? @runner {runners})
  (#any-of? @modifier {modifiers})) @call
"""
# A cheap test on the bytes: most files have no `runner.runner.modifier`, so they skip the second
# parse. A comment inside the callee hides the call from this.
_MAYBE_MODIFIED_RUNNER_PROPERTY = re.compile(
    rb"\.\s*(?:describe|it|test|beforeEach|afterEach|beforeAll|afterAll|suite)\s*\."
    rb"\s*(?:only|skip|each|todo|concurrent|failing)\b"
)


class _TestKey(NamedTuple):
    """The name and lines of the test block crg stores for a call."""

    name: str
    lines: Lines


class _RunnerProperty(NamedTuple):
    """The parts of a ``root.runner.modifier(…)`` call's callee that name its block."""

    root: str  # the name crg gives the block
    runner: str  # the name the call without its modifier gets


def name_modified_runner_properties_after_the_property(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Rename crg's block for each ``root.runner.modifier(…)`` call after ``runner``."""
    if not _MAYBE_MODIFIED_RUNNER_PROPERTY.search(source):
        return nodes, edges
    calls = _modified_runner_property_calls(parser, language, source)
    pairs = _pair_with_blocks(parser, source, calls, nodes)
    renamed = {id(block): _renamed(parser, source, block, call) for block, call in pairs}
    new_names = {
        parser._node_qualified(block): parser._node_qualified(renamed[id(block)])
        for block, _ in pairs
    }
    return (
        [renamed.get(id(node), node) for node in nodes],
        [_with_new_names(edge, new_names) for edge in edges],
    )


def _modified_runner_property_calls(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """Every ``root.runner.modifier(…)`` call in *source*, in source order."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    query = _modified_runner_property_query(ts_parser.language)
    calls = [captures["call"][0] for _, captures in QueryCursor(query).matches(root)]
    return sorted(calls, key=lambda call: call.start_byte)


@functools.lru_cache(maxsize=None)
def _modified_runner_property_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    runners = " ".join(f'"{name}"' for name in sorted(crg_parser._TEST_RUNNER_NAMES))
    modifiers = " ".join(
        f'"{name}"' for name in sorted(crg_parser.CodeParser._TEST_MODIFIER_SUFFIXES)
    )
    return Query(
        grammar, _MODIFIED_RUNNER_PROPERTY_QUERY.format(runners=runners, modifiers=modifiers)
    )


def _pair_with_blocks(
    parser: CodeParser, source: bytes, calls: list[Node], nodes: list[NodeInfo]
) -> list[tuple[NodeInfo, Node]]:
    """Match each test block crg made from a modified runner property with its call.

    crg makes a block only in a test file, so outside one no call finds a block. Two calls of one
    name on one line give two blocks of one name.
    """
    unmatched: defaultdict[_TestKey, list[Node]] = defaultdict(list)
    for call in calls:
        crg_name = _block_name(parser, source, call, _runner_property(call).root)
        unmatched[_TestKey(crg_name, lines(call))].append(call)

    pairs = []
    for node in nodes:
        candidates = unmatched[_TestKey(node.name, Lines(node.line_start, node.line_end))]
        if candidates:
            pairs.append((node, candidates.pop(0)))
    return pairs


def _runner_property(call: Node) -> _RunnerProperty:
    """The root and runner names of a ``root.runner.modifier(…)`` call."""
    runner_property = call.child_by_field_name("function").child_by_field_name("object")
    return _RunnerProperty(
        root=text(runner_property.child_by_field_name("object")),
        runner=text(runner_property.child_by_field_name("property")),
    )


def _block_name(parser: CodeParser, source: bytes, call: Node, runner: str) -> str:
    """The name crg gives *call*'s block when it names it after *runner*."""
    description = parser._get_test_description(call, source)
    base = f"{runner}:{description}" if description else runner
    return f"{base}@L{lines(call).first}"


def _renamed(parser: CodeParser, source: bytes, block: NodeInfo, call: Node) -> NodeInfo:
    """*block* with the name crg gives the same call written without its modifier."""
    return dataclasses.replace(
        block,
        name=_block_name(parser, source, call, _runner_property(call).runner),
        extra={**block.extra, "fork_rule": RULE_NAME},
    )


def _with_new_names(edge: EdgeInfo, new_names: dict[str, str]) -> EdgeInfo:
    """*edge*, naming each renamed block by its new name."""
    if edge.source not in new_names and edge.target not in new_names:
        return edge
    return changed(
        edge,
        RULE_NAME,
        source=new_names.get(edge.source, edge.source),
        target=new_names.get(edge.target, edge.target),
    )
