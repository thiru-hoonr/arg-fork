"""``const limit = new MaxLimit(); limit.check()`` binds to ``MaxLimit.check``.

Origin: fork rule ``new-expression-receiver-types`` (crg-fork, finding SYN-F-672, category G1 of
SYN-F-666). crg reads a receiver's class only from a type annotation, so a variable made with
``new`` has none, and its calls are bound by name alone: with two imported classes that both have
``check``, the call stays AMBIGUOUS.

The twin is the same file with the class written as the variable's type
(``const limit: MaxLimit = new MaxLimit()``), which is the type TypeScript gives the variable. The
expected call edges are crg's (with the fork's rules) for that twin. The annotation also adds
REFERENCES edges to the type; the rule takes only call edges, so only CALLS and TESTED_BY are
compared. Each test runs a full build and crg's post-build resolver passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import new_expression_receivers
from code_review_graph.rules.javascript.new_expression_receivers import (
    type_new_expression_receivers,
)

RULE_NAME = "new-expression-receiver-types"

# Two classes with the same method names, so a call by name alone is ambiguous.
LIBRARY = {
    "cache.ts": "export default class AdapterCache {\n  check() { return 4; }\n}\n",
    "limits.ts": (
        "export class MaxLimit {\n  check() { return 1; }\n  errorIf() {}\n}\n"
        "export class Box<T> {\n  check() { return 2; }\n}\n"
    ),
    "other.ts": "export class Other {\n  check() { return 3; }\n  errorIf() {}\n}\n",
}

IMPORTS = "import { MaxLimit, Box } from './limits';\nimport { Other } from './other';\n"


class StoredEdge:
    """A call edge as the graph stores it after the build: short ends, tier, and its extra."""

    def __init__(self, row: tuple, repo: Path) -> None:
        kind, source, target, line, tier, extra = row
        self.kind, self.line, self.tier = kind, line, tier
        self.source, self.target = short(source), short(target)
        # Paths in extra (crg's `ambiguous_targets`) are made relative, like the ends.
        self.extra = json.loads((extra or "{}").replace(f"{repo.as_posix()}/", ""))

    def row(self) -> tuple:
        return (self.kind, self.source, self.target, self.line, self.tier)


def short(qualified_name: str) -> str:
    return qualified_name.rpartition("/")[2]


def build(repo: Path, name: str, source: str) -> list[StoredEdge]:
    """The CALLS and TESTED_BY edges of *name* after a full build and crg's resolver passes."""
    repo.mkdir(parents=True, exist_ok=True)
    for relative, text in {**LIBRARY, name: source}.items():
        (repo / relative).write_text(text)
    graph_dir = repo / ".code-review-graph"
    graph_dir.mkdir(exist_ok=True)
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(repo, store)
        store.resolve_bare_call_targets()
        store.resolve_bare_tested_by_sources()
        store.refresh_target_resolution()
        rows = store._conn.execute(
            "SELECT kind, source_qualified, target_qualified, line, confidence_tier, extra "
            "FROM edges WHERE kind IN ('CALLS', 'TESTED_BY') AND file_path = ? "
            "ORDER BY kind, line, source_qualified, target_qualified",
            ((repo / name).as_posix(),),
        ).fetchall()
    return [StoredEdge(tuple(row), repo) for row in rows]


def rows(edges: list[StoredEdge]) -> list[tuple]:
    return [edge.row() for edge in edges]


def rows_and_extra(edges: list[StoredEdge], without_tag: bool = False) -> list[tuple]:
    """Each edge's row and extra; *without_tag* drops this rule's tag, which the twin lacks."""
    def extra(edge: StoredEdge) -> list:
        tag = edge.extra.get("fork_rule") == RULE_NAME
        return sorted((key, value) for key, value in edge.extra.items()
                      if not (key == "fork_rule" and tag and without_tag))
    return [(edge.row(), extra(edge)) for edge in edges]


def rule_failures(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings the rule runner logged for a rule that raised."""
    return [record.getMessage() for record in caplog.records if "fork rule" in record.getMessage()]


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(rule for rule in javascript.RULES if rule is not type_new_expression_receivers)
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the file, its source, and its twin (the class written as the variable's type).
TWIN_CASES = {
    "const": (
        "a.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n  limit.check();\n}\n",
        IMPORTS + "export function f() {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check();\n}\n",
    ),
    "let_with_arguments": (
        "b.ts",
        IMPORTS + "export function f() {\n  let limit = new MaxLimit(1, 2);\n  limit.check();\n}\n",
        IMPORTS + "export function f() {\n  let limit: MaxLimit = new MaxLimit(1, 2);\n"
        "  limit.check();\n}\n",
    ),
    "two_calls_on_one_variable": (
        "c.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n"
        "  limit.check();\n  limit.errorIf();\n}\n",
        IMPORTS + "export function f() {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check();\n  limit.errorIf();\n}\n",
    ),
    # The type arguments are part of the type.
    "generic_class": (
        "d.ts",
        IMPORTS + "export function f() {\n  const box = new Box<string>();\n  box.check();\n}\n",
        IMPORTS + "export function f() {\n  const box: Box<string> = new Box<string>();\n"
        "  box.check();\n}\n",
    ),
    # A test's call is also written as TESTED_BY from the called name: it follows the call.
    "in_a_test": (
        "e.test.ts",
        IMPORTS + "it('limits', () => {\n  const limit = new MaxLimit();\n  limit.check();\n});\n",
        IMPORTS + "it('limits', () => {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check();\n});\n",
    ),
    "class_in_the_same_file": (
        "f.ts",
        IMPORTS + "class Local {\n  check() {}\n}\nexport function f() {\n"
        "  const local = new Local();\n  local.check();\n}\n",
        IMPORTS + "class Local {\n  check() {}\n}\nexport function f() {\n"
        "  const local: Local = new Local();\n  local.check();\n}\n",
    ),
    "tsx": (
        "g.tsx",
        IMPORTS + "export function F() {\n  const limit = new MaxLimit();\n"
        "  limit.check();\n  return <div />;\n}\n",
        IMPORTS + "export function F() {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check();\n  return <div />;\n}\n",
    ),
    # The variable is used in a callback inside its scope.
    "used_in_a_nested_arrow": (
        "h.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n"
        "  return [1].map(() => limit.check());\n}\n",
        IMPORTS + "export function f() {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  return [1].map(() => limit.check());\n}\n",
    ),
    # crg keys a typed call by its line, receiver and method, so in the twin both calls on this
    # line take one binding; the rule gives what the twin gives.
    "two_classes_on_one_line": (
        "j.ts",
        IMPORTS + "export function f(x: boolean) {\n  const a = new MaxLimit(); "
        "if (x) { const a = new Other(); a.check(); } a.check();\n}\n",
        IMPORTS + "export function f(x: boolean) {\n  const a: MaxLimit = new MaxLimit(); "
        "if (x) { const a: Other = new Other(); a.check(); } a.check();\n}\n",
    ),
    # crg records no `member_call` for a call whose method is on the next line.
    "method_on_the_next_line": (
        "k.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n  limit\n"
        "    .check();\n}\n",
        IMPORTS + "export function f() {\n  const limit: MaxLimit = new MaxLimit();\n  limit\n"
        "    .check();\n}\n",
    ),
    # Calls on one line are told apart by receiver and by method.
    "another_receiver_on_the_same_line": (
        "l.ts",
        IMPORTS + "export function f(other: any) {\n  const limit = new MaxLimit();\n"
        "  limit.check(); other.check();\n}\n",
        IMPORTS + "export function f(other: any) {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check(); other.check();\n}\n",
    ),
    "two_methods_on_one_line": (
        "m.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n"
        "  limit.check(); limit.errorIf();\n}\n",
        IMPORTS + "export function f() {\n  const limit: MaxLimit = new MaxLimit();\n"
        "  limit.check(); limit.errorIf();\n}\n",
    ),
    # A typed variable in the same file is left as written, or the twin would not parse.
    "next_to_a_typed_variable": (
        "i.ts",
        IMPORTS + "export function f() {\n  const other: Other = new Other();\n"
        "  const limit = new MaxLimit();\n  limit.check();\n  other.check();\n}\n",
        IMPORTS + "export function f() {\n  const other: Other = new Other();\n"
        "  const limit: MaxLimit = new MaxLimit();\n  limit.check();\n  other.check();\n}\n",
    ),
}


@pytest.mark.parametrize("case", sorted(TWIN_CASES))
def test_call_on_a_variable_made_with_new_binds_like_its_twin(tmp_path, caplog, case):
    name, source, twin = TWIN_CASES[case]

    edges = build(tmp_path / "file", name, source)
    expected = build(tmp_path / "twin", name, twin)

    # The extra too: crg records the receiver's type once it binds through it.
    assert rows_and_extra(edges, without_tag=True) == rows_and_extra(expected)
    assert rule_failures(caplog) == []


def test_the_twin_binds_the_call_to_the_class_method(tmp_path):
    # The twin is the reference: it must bind, or the positive cases prove nothing.
    _, _, twin = TWIN_CASES["const"]

    edges = build(tmp_path, "a.ts", twin)

    assert ("CALLS", "a.ts::f", "limits.ts::MaxLimit.check", 5, "EXTRACTED") in rows(edges)


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "already_typed": (
        "x.ts",
        IMPORTS + "export function f() {\n  const limit: Other = new MaxLimit();\n"
        "  limit.check();\n}\n",
    ),
    "made_by_a_function": (
        "x.ts",
        IMPORTS + "export function f() {\n  const limit = make();\n  limit.check();\n}\n",
    ),
    "class_through_a_namespace": (
        "x.ts",
        "import * as limits from './limits';\nimport { Other } from './other';\n"
        "export function f() {\n  const limit = new limits.MaxLimit();\n  limit.check();\n}\n",
    ),
    "destructured": (
        "x.ts",
        IMPORTS + "export function f() {\n  const { check } = new MaxLimit();\n  check();\n}\n",
    ),
    "class_from_a_package": (
        "x.ts",
        IMPORTS + "import { Emitter } from 'events';\nexport function f() {\n"
        "  const emitter = new Emitter();\n  emitter.check();\n}\n",
    ),
    "builtin_class": (
        "x.ts",
        IMPORTS + "export function f() {\n  const m = new Map<string, number>();\n"
        "  m.check();\n}\n",
    ),
    # Around a parse error the twin is not used: the rewrite could change what the rest parses to.
    "file_with_a_parse_error": (
        "x.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n  limit.check();\n}\n"
        "export const broken = ;\n",
    ),
    "call_on_another_receiver": (
        "x.ts",
        IMPORTS + "export function f(other: any) {\n  const limit = new MaxLimit();\n"
        "  other.check();\n}\n",
    ),
    # A default import's local name is not the class's name; crg's typed lookup uses the local
    # name, so even the twin binds to no node, while crg's name match binds it right.
    "default_import_under_another_name": (
        "x.ts",
        "import Cache from './cache';\nexport function f() {\n  const cache = new Cache();\n"
        "  cache.check();\n}\n",
    ),
    # JavaScript has no type annotations: there is no twin.
    "javascript": (
        "x.js",
        "const { MaxLimit } = require('./limits');\nfunction f() {\n"
        "  const limit = new MaxLimit();\n  limit.check();\n}\nmodule.exports = f;\n",
    ),
}

# Shapes that look like the target but are not: the call is not on the variable made with new.
FALSE_POSITIVE_CASES = {
    "shadowed_by_a_parameter": (
        "x.ts",
        IMPORTS + "const limit = new MaxLimit();\nexport function f(limit: any) {\n"
        "  limit.check();\n}\n",
    ),
    "same_name_in_another_function": (
        "x.ts",
        IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n}\n"
        "export function g(limit: any) {\n  limit.check();\n}\n",
    ),
}

ALL_UNCHANGED = UNCHANGED_CASES | FALSE_POSITIVE_CASES


@pytest.mark.parametrize("case", sorted(ALL_UNCHANGED))
def test_shape_the_rule_does_not_target_is_unchanged(tmp_path, monkeypatch, caplog, case):
    name, source = ALL_UNCHANGED[case]

    with_rule = rows_and_extra(build(tmp_path / "with_rule", name, source))
    without_this_rule(monkeypatch)
    without_rule = rows_and_extra(build(tmp_path / "without_rule", name, source))

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = IMPORTS + (
        "it('t', () => {\n  const limit = new MaxLimit();\n  limit.check();\n"
        "  new Other().errorIf();\n"
        # Bound by crg already, through its annotation: the twin binds it the same, so no tag.
        "  const other: Other = new Other();\n  other.check();\n});\n"
    )

    edges = build(tmp_path, "t.test.ts", source)

    tagged = {(edge.kind, edge.source, edge.target) for edge in edges
              if edge.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {
        ("CALLS", "t.test.ts::it:t@L3", "limits.ts::MaxLimit.check"),
        ("TESTED_BY", "limits.ts::MaxLimit.check", "t.test.ts::it:t@L3"),
    }


def test_a_javascript_file_gets_no_twin(tmp_path, monkeypatch):
    read = spy_on_twins(monkeypatch)

    build(tmp_path, "j.js", "const { MaxLimit } = require('./limits');\n"
          "function f() {\n  const limit = new MaxLimit();\n  limit.check();\n}\n")

    assert read == []


def test_a_file_with_no_call_on_such_a_variable_gets_no_twin(tmp_path, monkeypatch):
    read = spy_on_twins(monkeypatch)

    build(tmp_path, "n.ts", IMPORTS + "export function f() {\n  const limit = new MaxLimit();\n"
          "  return limit;\n}\n")

    assert read == []


def spy_on_twins(monkeypatch: pytest.MonkeyPatch) -> list:
    """Record each twin the rule reads, and read none."""
    read: list = []
    monkeypatch.setattr(new_expression_receivers, "twin_through_earlier_rules",
                        lambda *args: read.append(args))
    return read
