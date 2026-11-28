"""Mark a Ruby call made on ``self.class`` with ``receiver: self.class``.

In an instance method, ``self.class.reconfirmable`` calls a method of the object's class itself,
not of the object. crg 2.4.0 stores the call with no receiver, as a call named ``reconfirmable``,
so it is looked up like any other name (SYN-F-654)::

    module Confirmable
      def pending_reconfirmation?
        self.class.reconfirmable && unconfirmed_email.present?   # a class method of the model
      end
    end

The rule marks each call whose receiver is written ``self.class`` with ``receiver: self.class`` and
gives it its plain name, for crg's resolver to look up among the class's own methods.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from ._syntax import changed, last_part, lines, text

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "class-of-self-receivers"

_RECEIVER = "receiver"
#: ``receiver`` value on a call made on ``self.class`` (read by crg's resolver, graph.py).
CLASS_OF_SELF = "self.class"
_CALL = "call"
_SELF = "self"
_CLASS = "class"


def mark_calls_on_class_of_self(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Mark each call on `self.class` with `receiver: self.class`."""
    root = parser._get_parser(language).parse(source).root_node
    places = _calls_on_class_of_self(root)
    if not places:
        return nodes, edges
    marked = []
    for edge in edges:
        place = (edge.line, last_part(edge.target))
        if edge.kind == "CALLS" and place in places:
            extra = {**edge.extra, _RECEIVER: CLASS_OF_SELF}
            edge = changed(dataclasses.replace(edge, extra=extra), RULE_NAME,
                           target=last_part(edge.target))
        marked.append(edge)
    return nodes, marked


def _calls_on_class_of_self(root: Node) -> set[tuple[int, str]]:
    """(line, method) of every call written `self.class.method`."""
    found = set()
    pending = [root]
    while pending:
        node = pending.pop()
        pending.extend(node.children)
        if node.type != _CALL:
            continue
        receiver = node.child_by_field_name("receiver")
        method = node.child_by_field_name("method")
        if receiver is None or method is None or receiver.type != _CALL:
            continue
        inner_receiver = receiver.child_by_field_name("receiver")
        inner_method = receiver.child_by_field_name("method")
        if (
            inner_receiver is not None and inner_receiver.type == _SELF
            and inner_method is not None and text(inner_method) == _CLASS
        ):
            found.add((lines(method).first, text(method)))
    return found
