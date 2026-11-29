"""How a rule changes crg's edges the way crg itself would, and tags each edge it changes.

A rule that fixes a call crg misreads writes a twin (the same file, rewritten so crg reads the
call) and takes crg's call edges for the twin: :func:`rewritten` and :func:`twin_call_edges`.
A rule that fixes an import crg cannot resolve writes the twin with that import's specifier
replaced by one crg resolves, and takes crg's targets for the twin: :func:`retarget_imports`.
"""

from __future__ import annotations

import dataclasses
import functools
import logging
import os
from collections import Counter
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, NamedTuple

from tree_sitter import Query, QueryCursor

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo
    from .._rule import Rule

logger = logging.getLogger(__name__)

# The edges crg makes for a call: the call, and its reverse when a test makes it.
CALL_EDGE_KINDS = frozenset({"CALLS", "TESTED_BY"})

# The text of every string in the file: an import's specifier is one of them.
_STRING_QUERY = "(string (string_fragment) @text)"


class CallEdgeKey(NamedTuple):
    """What makes two call edges the same edge: all they record, the rule tag aside."""

    kind: str
    source: str
    target: str
    line: int
    extra: str


class Edit(NamedTuple):
    """Replace the source bytes from *start* to *end* with *text*."""

    start: int
    end: int
    text: bytes


def changed(edge: EdgeInfo, rule_name: str, **fields: Any) -> EdgeInfo:
    """*edge* with *fields* changed, tagged with the rule that changed it."""
    return dataclasses.replace(edge, **fields, extra={**edge.extra, "fork_rule": rule_name})


def spans(node: NodeInfo, line: int) -> bool:
    """Whether *line* is within *node*'s lines."""
    return node.line_start <= line <= node.line_end


def unresolved_targets(
    parser: CodeParser, removed: list[NodeInfo], kept: list[NodeInfo]
) -> dict[str, str]:
    """For each removed Function no kept node replaces, the target crg writes in its place.

    crg points a call such as ``resolve()`` at a same-file Function ``resolve``; with no such
    Function, the target is the name as written.
    """
    names = {node.name for node in removed}
    still_defined = {parser._node_qualified(node) for node in kept if node.name in names}
    return {
        parser._node_qualified(node): node.name
        for node in removed
        if parser._node_qualified(node) not in still_defined
    }


def unresolved(edge: EdgeInfo, targets: dict[str, str], rule_name: str) -> EdgeInfo:
    """*edge*, pointing at the plain name wherever it pointed at a removed Function."""
    if edge.target in targets:
        edge = changed(edge, rule_name, target=targets[edge.target])
    if edge.kind == "TESTED_BY" and edge.source in targets:
        # The reverse of a test's call to the removed Function: it follows the call to the name.
        edge = changed(edge, rule_name, source=targets[edge.source])
    return edge


def given_to_owner(
    parser: CodeParser, edge: EdgeInfo, owner: NodeInfo | None, rule_name: str
) -> list[EdgeInfo]:
    """*edge* moved to *owner* or the file, with the TESTED_BY crg adds when *owner* is a test."""
    owner_name = parser._node_qualified(owner) if owner else edge.file_path
    moved = changed(edge, rule_name, source=owner_name)
    if moved.kind == "CALLS" and owner is not None and owner.is_test:
        tested_by = dataclasses.replace(
            moved, kind="TESTED_BY", source=moved.target, target=owner_name
        )
        return [moved, tested_by]
    return [moved]


def rewritten(source: bytes, edits: list[Edit]) -> bytes:
    """*source* with *edits* made; they must not overlap."""
    for edit in sorted(edits, reverse=True):  # from the end, so earlier offsets stay right
        source = source[: edit.start] + edit.text + source[edit.end :]
    return source


def twin_call_edges(
    parser: CodeParser,
    language: str,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
    twin_source: bytes,
    rule_name: str,
) -> list[EdgeInfo]:
    """The call edges crg makes for the twin and not for the file, tagged.

    A twin is the file rewritten so crg reads a call it misses, with every line kept in place, so
    its edges and the file's can be compared line by line. A twin that does not parse cleanly
    adds nothing: around a parse error the rewrite can change what the rest of the file parses to.
    """
    already_made = Counter(_call_key(edge) for edge in edges if edge.kind in CALL_EDGE_KINDS)
    added = []
    for edge in twin_edges(parser, language, nodes, twin_source, rule_name) or []:
        if edge.kind not in CALL_EDGE_KINDS:
            continue
        key = _call_key(edge)
        if already_made[key] > 0:
            already_made[key] -= 1
        else:
            added.append(changed(edge, rule_name))
    return added


def twin_edges(
    parser: CodeParser,
    language: str,
    nodes: list[NodeInfo],
    twin_source: bytes,
    rule_name: str,
) -> list[EdgeInfo] | None:
    """crg's edges for the twin, read as crg reads the file and with no fork rule; None if unsafe.

    A twin that does not parse cleanly gives None: around a parse error the rewrite can change
    what the rest of the file parses to.
    """
    if parser._get_parser(language).parse(twin_source).root_node.has_error:
        logger.debug("fork rule %s skipped a twin that does not parse cleanly", rule_name)
        return None
    _, edges = parser._extract_bytes(file_path(nodes), twin_source)
    return edges


def retarget_imports(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
    retargets: dict[str, str],
    rule: Rule,
    rule_name: str,
) -> list[EdgeInfo]:
    """*edges* as the twin gets them, the twin being the file with each specifier that is a key of
    *retargets* written as its value; *edges* unchanged when the twin does not parse cleanly.

    The twin is read as the file was: by crg, then by the fork rules that run before *rule*, so
    each of its edges stands where the file's does. An edge the twin gives other ends or another
    extra (the import, every use of a name it brings in, a test's TESTED_BY back from that name)
    is replaced by the twin's.
    """
    edits = [
        Edit(text.start_byte, text.end_byte, retargets[text.text.decode()].encode())
        for text in _strings(parser, language, source)
        if text.text.decode() in retargets
    ]
    twin = twin_through_earlier_rules(parser, language, nodes, rewritten(source, edits), rule)
    if twin is None:
        return edges
    # Matched by what an edge records, not by position or tag: in the twin a fork rule may make
    # an edge crg made in the file, and give the edges another order.
    # The file's own edge is kept where the twin has it, so its provenance stays as it was.
    file_edges = {_untagged_key(edge): edge for edge in edges}
    return [
        file_edges.get(_untagged_key(twin_edge)) or changed(twin_edge, rule_name)
        for twin_edge in twin
    ]


class TwinCallKey(NamedTuple):
    """A call edge by what a twin leaves alone: kind, the end it does not bind, line, receiver
    and method; crg keys the calls it binds through a type the same way."""

    kind: str
    unbound_end: str
    line: int
    receiver: str
    method: str


def receiver(edge: EdgeInfo) -> str | None:
    """The receiver crg records for a member call, if the edge is one."""
    value = edge.extra.get("receiver")
    return value if isinstance(value, str) else None


def with_twin_call_bindings(
    edges: list[EdgeInfo],
    twin: list[EdgeInfo],
    rule_name: str,
    renames: Mapping[str, str] | None = None,
) -> list[EdgeInfo]:
    """*edges*, each call the twin binds to a node taking the twin's binding and extra, tagged.

    For a twin that writes a type or an import the file leaves out: that gives the twin
    REFERENCES or IMPORTS_FROM edges the file does not have, so only call edges are taken, and
    only where the twin binds. *renames* maps each name the twin writes differently to its twin
    name, so a file's call is matched to the twin's (`Users.create` to `UsersService.create`).
    """
    bindings = _twin_bindings(twin)
    return [_bound(edge, bindings, rule_name, renames or {}) for edge in edges]


def relative_module(caller: Path, target: Path) -> str:
    """*target* as a relative module from *caller*'s directory; crg resolves it with its
    extension."""
    relative = PurePosixPath(Path(os.path.relpath(target, caller.parent)).as_posix())
    module = str(relative)
    return module if module.startswith(".") else f"./{module}"


def file_path(nodes: list[NodeInfo]) -> Path:
    """The parsed file's path, from crg's File node: a rule is not given the path."""
    for node in nodes:
        if node.kind == "File":
            return Path(node.file_path)
    raise ValueError(f"no File node among crg's {len(nodes)} nodes: the file's path is unknown")


def _call_key(edge: EdgeInfo) -> CallEdgeKey:
    """The key two call edges share when they are the same edge."""
    extra = repr(sorted(edge.extra.items()))
    return CallEdgeKey(edge.kind, edge.source, edge.target, edge.line, extra)


def twin_through_earlier_rules(
    parser: CodeParser, language: str, nodes: list[NodeInfo], twin_source: bytes, rule: Rule
) -> list[EdgeInfo] | None:
    """The twin's edges after crg and the fork rules before *rule*; None if it does not parse
    cleanly."""
    if parser._get_parser(language).parse(twin_source).root_node.has_error:
        return None
    from . import RULES  # the package imports this module, so its rules are read when called

    twin_nodes, twin = parser._extract_bytes(file_path(nodes), twin_source)
    for earlier in RULES[: RULES.index(rule)]:
        twin_nodes, twin = earlier(parser, language, twin_source, twin_nodes, twin)
    return twin


def _untagged_key(edge: EdgeInfo) -> CallEdgeKey:
    """What *edge* records, without the tag of the fork rule that made it."""
    extra = repr(sorted((k, v) for k, v in edge.extra.items() if k != "fork_rule"))
    return CallEdgeKey(edge.kind, edge.source, edge.target, edge.line, extra)


def _strings(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """The text inside every quoted string in the file."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    return QueryCursor(_string_query(ts_parser.language)).captures(root).get("text", [])


@functools.lru_cache(maxsize=None)
def _string_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _STRING_QUERY)


def _twin_bindings(twin: list[EdgeInfo]) -> dict[TwinCallKey, EdgeInfo]:
    """The twin's bound call edges, by key."""
    # Every bound edge, not only those the type reaches: elsewhere the twin binds as the file
    # did, so taking its binding there changes nothing. crg binds a typed call by its line,
    # receiver and method, so edges with one key are bound one way.
    return {
        key: edge for edge in twin
        if (key := _twin_call_key(edge, {})) is not None and _is_bound(edge)
    }


def _twin_call_key(edge: EdgeInfo, renames: Mapping[str, str]) -> TwinCallKey | None:
    """*edge*'s key, its receiver and method written as the twin writes them: a CALLS edge by
    its caller, a TESTED_BY edge by its test."""
    # Not `member_call`: crg leaves it out of a call whose receiver and method are on two lines.
    # A call with no receiver (`f()`, `new X()`) has the empty one.
    called_on = receiver(edge) or ""
    called_on = renames.get(called_on, called_on)
    if edge.kind == "CALLS":
        method = _method(edge.target)
        return TwinCallKey(edge.kind, edge.source, edge.line, called_on,
                           renames.get(method, method))
    if edge.kind == "TESTED_BY":
        method = _method(edge.source)
        return TwinCallKey(edge.kind, edge.target, edge.line, called_on,
                           renames.get(method, method))
    return None


def _method(called: str) -> str:
    """The method's name in a called end, bound (`file::Class.method`) or not (`method`)."""
    return called.rsplit("::", 1)[-1].rsplit(".", 1)[-1]


def _is_bound(edge: EdgeInfo) -> bool:
    """Whether crg bound the called end to a node: a twin is used only where it binds."""
    called = edge.target if edge.kind == "CALLS" else edge.source
    return "::" in called


def _bound(
    edge: EdgeInfo,
    bindings: dict[TwinCallKey, EdgeInfo],
    rule_name: str,
    renames: Mapping[str, str],
) -> EdgeInfo:
    """*edge* as the twin binds it, tagged; *edge* itself where the twin does not bind it."""
    key = _twin_call_key(edge, renames)
    twin = bindings.get(key) if key is not None else None
    if twin is None or _same_call(edge, twin):
        return edge
    with_extra = dataclasses.replace(edge, extra=dict(twin.extra))
    return changed(with_extra, rule_name, source=twin.source, target=twin.target)


def _same_call(edge: EdgeInfo, twin: EdgeInfo) -> bool:
    """Whether the twin records *edge* as the file does."""
    # The twin is read through the same earlier rules, so an earlier rule's tag is on both.
    return (edge.source, edge.target, edge.extra) == (twin.source, twin.target, twin.extra)
