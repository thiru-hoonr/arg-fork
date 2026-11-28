"""A runner property with a modifier, ``test.describe.skip('x', fn)``, is named ``describe:x``.

Origin: SYN-F-587; fork rule ``modified-runner-properties`` (crg-fork, branch ``fork/rules``). For
a callee ending in a modifier (``only``, ``skip``, …) crg names the block after the first name of
the callee, so Playwright's ``test.describe.skip('x', fn)`` becomes ``test:x``. Without the
modifier, ``test.describe('x', fn)`` is ``describe:x``; that twin, written on the same lines, gives
the expected graph.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript

RULE_NAME = "modified-runner-properties"
RULE_ENTRY = "name_modified_runner_properties_after_the_property"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[str], list[str]]:
    """Every node and edge as a plain row; the rules' own tags are left out, the twin has none."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        repr((
            n.kind, n.name, n.line_start, n.line_end, n.parent_name, n.params, n.return_type,
            n.is_test, sorted((k, v) for k, v in n.extra.items() if k != "fork_rule"),
        )).replace(root, "")
        for n in nodes
    )
    edge_rows = sorted(
        repr((
            e.kind, e.source, e.target, e.line,
            sorted((k, v) for k, v in e.extra.items() if k != "fork_rule"),
        )).replace(root, "")
        for e in edges
    )
    return node_rows, edge_rows


# Each case: the runner property with a modifier, then its twin without the modifier.
TWIN_CASES = {
    "describe_skip.spec.ts": (
        "test.describe.skip('x', () => {\n  test('y', () => run());\n});\n",
        "test.describe('x', () => {\n  test('y', () => run());\n});\n",
    ),
    "describe_only.spec.ts": (
        "test.describe.only('x', () => {\n  run();\n});\n",
        "test.describe('x', () => {\n  run();\n});\n",
    ),
    "inside_a_block.spec.ts": (
        "describe('a', () => {\n  test.describe.skip('x', () => {\n    run();\n  });\n});\n",
        "describe('a', () => {\n  test.describe('x', () => {\n    run();\n  });\n});\n",
    ),
    "no_description.spec.ts": (
        "test.describe.skip(() => {\n  run();\n});\n",
        "test.describe(() => {\n  run();\n});\n",
    ),
    "template_description.spec.ts": (
        "test.describe.skip(`x ${kind}`, () => {\n  run();\n});\n",
        "test.describe(`x ${kind}`, () => {\n  run();\n});\n",
    ),
    # Both blocks are `test:x@L1` to crg; each must be renamed.
    "two_of_one_name_on_one_line.spec.ts": (
        "test.describe.skip('x', () => a()); test.describe.only('x', () => b());\n",
        "test.describe('x', () => a()); test.describe('x', () => b());\n",
    ),
    "hook_property.spec.ts": (
        "test.beforeEach.skip(() => {\n  reset();\n});\n",
        "test.beforeEach(() => {\n  reset();\n});\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_modified_runner_property_gives_the_twins_graph(tmp_path, name):
    modified, twin = TWIN_CASES[name]

    assert graph_rows(tmp_path / "modified", name, modified) == graph_rows(
        tmp_path / "twin", name, twin
    )


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "runner_with_a_modifier.spec.ts": (
        "describe.skip('x', () => {\n  it.only('y', () => run());\n});\n"
    ),
    "runner_property.spec.ts": "test.describe('x', () => {\n  run();\n});\n",
    # Two modifiers: crg makes no block at all; that is not this rule's mistake.
    "two_modifiers.spec.ts": "test.describe.only.skip('x', () => {\n  run();\n});\n",
    "outside_a_test_file.ts": "test.describe.skip('x', () => {\n  run();\n});\n",
    # `serial` is no modifier, so crg makes no block of it: the block of the same name beside it
    # is the plain `test('x', …)`. The last line lets the file through the rule's byte test.
    "property_without_a_modifier_beside_a_test.spec.ts": (
        "test.describe.serial('x', () => a()); test('x', () => b());\n"
        "const skipped = test.describe.skip;\n"
    ),
}

# Shapes that look like a modified runner property but are not a runner's.
FALSE_POSITIVE_CASES = {
    "property_of_another_object.spec.ts": "page.describe.skip('x', () => {\n  run();\n});\n",
    "modifier_on_a_runner_named_method.spec.ts": "/a/.test.skip('x', () => {\n  run();\n});\n",
    # Playwright's `test.step` is no runner: crg's block `test:x` is not the reference's either.
    # The last line lets the file through the rule's byte test.
    "modifier_on_a_property_that_is_not_a_runner.spec.ts": (
        "test.step.skip('x', () => {\n  run();\n});\nconst skipped = test.describe.skip;\n"
    ),
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_modified_runner_properties_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    other_rules = tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)
    monkeypatch.setattr(javascript, "RULES", other_rules)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


def test_nodes_and_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "f.spec.ts", """\
        describe('a', () => {
          test.describe.skip('x', () => run());
        });
    """)

    tagged_nodes = {n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    tagged_edges = {
        (e.kind, e.source.rsplit("::", 1)[-1], e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged_nodes == {"describe:x@L2"}
    assert tagged_edges == {
        ("CONTAINS", "describe:a@L1", "describe:x@L2"),
        ("CALLS", "describe:x@L2", "run"),
        ("TESTED_BY", "run", "describe:x@L2"),
    }
