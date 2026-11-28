"""A decorated, exported class starts at its first decorator (``@A\\nexport class X``: line 1).

Origin: SYN-F-578; fork rule ``exported-decorated-class-lines`` (crg-fork, branch ``fork/rules``).
tree-sitter puts the decorators of ``@A export class X`` on the export statement, so crg starts the
class at ``export``. Written ``export @A class X`` (valid TypeScript and JavaScript), the
decorators belong to the class and crg starts it at the first ``@``. That form is the twin of
every case here.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.exported_decorated_classes import (
    start_exported_decorated_classes_at_their_decorator,
)

RULE_NAME = "exported-decorated-class-lines"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    """The graph as comparable rows, without the rule's tag (the twin has none to compare)."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (
            n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.parent_name, n.params,
            n.return_type, n.is_test, repr(sorted(without_tag(n.extra).items())),
        )
        for n in nodes
    )
    edge_rows = sorted(
        (e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line) for e in edges
    )
    return node_rows, edge_rows


def without_tag(extra: dict) -> dict:
    return {key: value for key, value in extra.items() if key != "fork_rule"}


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch off this rule only; the other fork rules stay on, on both sides of a comparison."""
    others = tuple(
        rule for rule in javascript.RULES
        if rule is not start_exported_decorated_classes_at_their_decorator
    )
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the class with its decorators before `export`, then its twin with them after.
TWIN_CASES = {
    "one_decorator.ts": (
        "@Injectable()\nexport class A {}\n",
        "export @Injectable()\nclass A {}\n",
    ),
    "extends_and_implements.ts": (
        "@Injectable()\nexport class A extends B implements C {}\n",
        "export @Injectable()\nclass A extends B implements C {}\n",
    ),
    "methods_and_calls.ts": (
        "@Controller()\nexport class A {\n  @Get()\n  run() {\n    return go();\n  }\n}\n",
        "export @Controller()\nclass A {\n  @Get()\n  run() {\n    return go();\n  }\n}\n",
    ),
    "decorators_on_several_lines.ts": (
        "@Entity()\n@Index(['a'])\nexport class A {}\n",
        "export @Entity()\n@Index(['a'])\nclass A {}\n",
    ),
    "decorator_arguments_on_several_lines.ts": (
        "@Module({\n  imports: [B],\n})\nexport class A {}\n",
        "export @Module({\n  imports: [B],\n})\nclass A {}\n",
    ),
    "export_default.ts": (
        "@Injectable()\nexport default class A {}\n",
        "export default @Injectable()\nclass A {}\n",
    ),
    "abstract.ts": (
        "@Injectable()\nexport abstract class A {}\n",
        "export @Injectable()\nabstract class A {}\n",
    ),
    "javascript.js": (
        "@observer\nexport class A {}\n",
        "export @observer\nclass A {}\n",
    ),
    "tsx.tsx": (
        "@observer\nexport class A {\n  render() {\n    return <div />;\n  }\n}\n",
        "export @observer\nclass A {\n  render() {\n    return <div />;\n  }\n}\n",
    ),
    "after_other_code.ts": (
        "import { B } from './b';\n\n@Injectable()\nexport class A extends B {}\n",
        "import { B } from './b';\n\nexport @Injectable()\nclass A extends B {}\n",
    ),
    "two_classes.ts": (
        "@A()\nexport class X {}\n\n@B()\nexport class Y extends X {}\n",
        "export @A()\nclass X {}\n\nexport @B()\nclass Y extends X {}\n",
    ),
    # crg writes a class field's call on the class line, from the file: it stays on its line.
    "call_on_the_class_line.ts": (
        "@Injectable()\nexport class A { y = f(); }\n",
        "export @Injectable()\nclass A { y = f(); }\n",
    ),
    # crg writes REFERENCES from the class at the line of the type it names, here the class line:
    # those stay on it. (crg makes no REFERENCES for a one-letter name, hence the longer names.)
    "imported_type_argument_on_the_class_line.ts": (
        "import { Driver } from './driver';\n\n"
        "@Injectable()\nexport class Factory extends Base<Driver> {}\n",
        "import { Driver } from './driver';\n\n"
        "export @Injectable()\nclass Factory extends Base<Driver> {}\n",
    ),
    "self_reference_on_the_class_line.ts": (
        "@Entity('role')\nexport class Role extends Base implements Required<Role> {}\n",
        "export @Entity('role')\nclass Role extends Base implements Required<Role> {}\n",
    ),
    # Declaration merging: the interface has the class's qualified name; its edges stay put.
    "merged_with_an_interface.ts": (
        "export interface A extends X {}\n\n@Injectable()\nexport class A extends B {}\n",
        "export interface A extends X {}\n\nexport @Injectable()\nclass A extends B {}\n",
    ),
    "inside_a_namespace.ts": (
        "export namespace N {\n  @A()\n  export class X {}\n}\n",
        "export namespace N {\n  export @A()\n  class X {}\n}\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_exported_decorated_class_gives_the_same_graph_as_its_twin(tmp_path, name):
    decorators_first, export_first = TWIN_CASES[name]

    decorators_first_graph = graph_rows(tmp_path / "decorators_first", name, decorators_first)
    export_first_graph = graph_rows(tmp_path / "export_first", name, export_first)

    assert decorators_first_graph == export_first_graph


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "exported_without_decorator.ts": "export class A extends B {}\n",
    "decorated_without_export.ts": "@Injectable()\nclass A extends B {}\n",
    "decorators_after_export.ts": "export @Injectable()\nclass A extends B {}\n",
    "decorated_method_only.ts": "export class A {\n  @Get()\n  run() {}\n}\n",
    "exported_interface.ts": "export interface I {\n  a: string;\n}\n",
    "decorated_inside_a_function.ts": "function f() {\n  @A()\n  class X {}\n}\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_shapes_that_are_not_exported_decorated_classes_are_unchanged(tmp_path, monkeypatch, name):
    source = UNCHANGED_CASES[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    without_this_rule(monkeypatch)
    without_rules = graph_rows(tmp_path / "without_rules", name, source)

    assert with_rules == without_rules


def class_starts(directory: Path, name: str, source: str) -> set[tuple[str, int]]:
    """Each stored Class as (name, first line)."""
    nodes, _ = parse(directory, name, source)
    return {(n.name, n.line_start) for n in nodes if n.kind == "Class"}


# False positive: looks like the target, but crg stores no Class for an anonymous class.
def test_anonymous_exported_decorated_class_changes_nothing(tmp_path, monkeypatch):
    source = "@Injectable()\nexport default class {}\n"

    with_rules = graph_rows(tmp_path / "with_rules", "a.ts", source)
    without_this_rule(monkeypatch)
    without_rules = graph_rows(tmp_path / "without_rules", "a.ts", source)

    assert with_rules == without_rules


# False positive: another class of the same name, at another line, is not the exported one.
def test_class_of_the_same_name_elsewhere_keeps_its_line(tmp_path):
    source = "function f() {\n  class X {}\n}\n\n@A()\nexport class X {}\n"

    starts = class_starts(tmp_path, "a.ts", source)

    assert starts == {("X", 2), ("X", 5)}


def test_class_and_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "a.ts", """\
        @Injectable()
        export class A extends B {
          run() {}
        }
    """)

    tagged_nodes = {(n.kind, n.name) for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    tagged_edges = {
        (e.kind, Path(e.source.rsplit("::", 1)[-1]).name, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged_nodes == {("Class", "A")}
    assert tagged_edges == {("CONTAINS", "a.ts", "A"), ("INHERITS", "A", "B")}
