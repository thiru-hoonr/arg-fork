"""A table-driven test, ``it.each(table)('name', fn)``, is one test block: the outer call.

Origin: SYN-F-584; fork rule ``each-table-tests`` (crg-fork, branch ``fork/rules``). crg stores
the inner ``it.each(table)`` call as ``it@L<line>``, with no description and only the table's
lines, and gives the calls in ``fn`` to the enclosing block. The twin of every case here is the
same call written ``it([table], 'name', fn)`` on the same lines, which crg stores as one block.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript

RULE_NAME = "each-table-tests"
RULE_ENTRY = "store_each_tables_as_the_outer_call"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    """Every node and edge as plain rows; the rules' own tags are left out, the twin has none."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (
            n.kind, n.name.replace(root, ""), n.line_start, n.line_end,
            n.parent_name, n.params, n.return_type, n.is_test,
            repr(sorted((k, v) for k, v in n.extra.items() if k != "fork_rule")),
        )
        for n in nodes
    )
    edge_rows = sorted(
        (
            e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line,
            repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
    )
    return node_rows, edge_rows


# Each case: the each-table form, then its twin with the table as the first argument.
TWIN_CASES = {
    "array_table.test.js": (
        "describe('paths', () => {\n"
        "  it.each(['a', 'b'])('accepts %s', (path) => {\n"
        "    expect(isOk(path)).toBe(true);\n"
        "  });\n"
        "});\n",
        "describe('paths', () => {\n"
        "  it([['a', 'b']], 'accepts %s', (path) => {\n"
        "    expect(isOk(path)).toBe(true);\n"
        "  });\n"
        "});\n",
    ),
    "table_over_several_lines.test.js": (
        "it.each([\n  ['a'],\n  ['b'],\n])('accepts %s', (path) => {\n  check(path);\n});\n",
        "it([[\n  ['a'],\n  ['b'],\n]], 'accepts %s', (path) => {\n  check(path);\n});\n",
    ),
    "table_from_a_call.test.js": (
        "it.each(makeCases())('x', () => {\n  run();\n});\n",
        "it([makeCases()], 'x', () => {\n  run();\n});\n",
    ),
    "tagged_template_table.test.js": (
        "it.each`\n  a | b\n  ${1} | ${2}\n`('adds $a', ({ a }) => {\n  run(a);\n});\n",
        "it([`\n  a | b\n  ${1} | ${2}\n`], 'adds $a', ({ a }) => {\n  run(a);\n});\n",
    ),
    "describe_each.test.js": (
        "describe.each([1])('n %s', (n) => {\n  it('x', () => {\n    run(n);\n  });\n});\n",
        "describe([[1]], 'n %s', (n) => {\n  it('x', () => {\n    run(n);\n  });\n});\n",
    ),
    "test_each.test.ts": (
        "test.each([1])('n %s', (n: number) => {\n  run(n);\n});\n",
        "test([[1]], 'n %s', (n: number) => {\n  run(n);\n});\n",
    ),
    "only_modifier.test.js": (
        "it.only.each([1])('x', () => {\n  run();\n});\n",
        "it.only([[1]], 'x', () => {\n  run();\n});\n",
    ),
    "concurrent_modifier.test.js": (
        "test.concurrent.each([1])('x', async () => {\n  await run();\n});\n",
        "test.concurrent([[1]], 'x', async () => {\n  await run();\n});\n",
    ),
    "template_description.test.js": (
        "it.each([1])(`adds ${kind}`, () => {\n  run();\n});\n",
        "it([[1]], `adds ${kind}`, () => {\n  run();\n});\n",
    ),
    "no_description.test.js": (
        "it.each(cases)(title, () => {\n  run();\n});\n",
        "it([cases], title, () => {\n  run();\n});\n",
    ),
    "inside_a_function.test.js": (
        "function suite() {\n  it.each([1])('x', () => {\n    run();\n  });\n}\n",
        "function suite() {\n  it([[1]], 'x', () => {\n    run();\n  });\n}\n",
    ),
    "call_inside_a_nested_callback.test.js": (
        "it.each([1])('x', () => {\n  items.forEach((i) => run(i));\n});\n",
        "it([[1]], 'x', () => {\n  items.forEach((i) => run(i));\n});\n",
    ),
    # crg makes a Function `i` of `i => …`; the callback-parameter rule then gives `run` to the
    # block around it, which must already be the each-table test.
    "bare_parameter_callback_inside.test.js": (
        "it.each([1])('x', () => {\n  items.forEach(i => run(i));\n});\n",
        "it([[1]], 'x', () => {\n  items.forEach(i => run(i));\n});\n",
    ),
    # The object-property rule adds a Function `load` and takes its calls from the block around
    # it, which it finds by crg's test-block name: the each-table test's name must still parse.
    "object_property_function_inside.test.js": (
        "it.each([1])('x', () => {\n  const api = { load: () => fetch() };\n  run(api);\n});\n",
        "it([[1]], 'x', () => {\n  const api = { load: () => fetch() };\n  run(api);\n});\n",
    ),
    "object_property_function_inside_a_described_each.test.js": (
        "describe('d', () => {\n"
        "  it.each([1])('x %s', () => {\n"
        "    const api = { load: () => fetch() };\n"
        "    run(api);\n"
        "  });\n"
        "});\n",
        "describe('d', () => {\n"
        "  it([[1]], 'x %s', () => {\n"
        "    const api = { load: () => fetch() };\n"
        "    run(api);\n"
        "  });\n"
        "});\n",
    ),
    # crg makes a block `test@L3` of `/a/.test(s)`, named after the callee's last name, not its
    # first; the each-table test must hold it as the twin does.
    "runner_named_method_inside.test.js": (
        "describe('d', () => {\n  it.each([1])('x', (s) => {\n    /a/.test(s);\n  });\n});\n",
        "describe('d', () => {\n  it([[1]], 'x', (s) => {\n    /a/.test(s);\n  });\n});\n",
    ),
    # crg names a runner property's block after the property: `describe@…`, not `test@…`.
    "runner_property_inside.test.ts": (
        "describe.each([1])('x', () => {\n  test.describe('d', () => run());\n});\n",
        "describe([[1]], 'x', () => {\n  test.describe('d', () => run());\n});\n",
    ),
    "named_function_inside.test.js": (
        "it.each([1])('x', () => {\n  function helper() {\n    g();\n  }\n  helper();\n});\n",
        "it([[1]], 'x', () => {\n  function helper() {\n    g();\n  }\n  helper();\n});\n",
    ),
    "type_in_the_callback.test.ts": (
        "class Job {}\nit.each([1])('x', (job: Job) => {\n  run(job);\n});\n",
        "class Job {}\nit([[1]], 'x', (job: Job) => {\n  run(job);\n});\n",
    ),
    # The type argument is beside the table, not in it; crg gives its REFERENCES to the block.
    "type_argument_on_the_table.test.ts": (
        "class Job {}\nit.each<[Job]>([[job]])('x', (j) => {\n  run(j);\n});\n",
        "class Job {}\nit<[Job]>([[[job]]], 'x', (j) => {\n  run(j);\n});\n",
    ),
    "each_inside_each.test.js": (
        "describe.each([1])('outer %s', () => {\n"
        "  it.each([2])('inner %s', () => {\n"
        "    run();\n"
        "  });\n"
        "});\n",
        "describe([[1]], 'outer %s', () => {\n"
        "  it([[2]], 'inner %s', () => {\n"
        "    run();\n"
        "  });\n"
        "});\n",
    ),
    # crg's blocks for both inner calls span line 1, as the outer test does; neither owns `a`.
    "each_inside_each_on_one_line.test.js": (
        "describe.each([1])('x', () => it.each([2])('y', () => a()));\n",
        "describe([[1]], 'x', () => it([[2]], 'y', () => a()));\n",
    ),
    "two_on_one_line.test.js": (
        "it.each([1])('x', () => a()); it.each([2])('y', () => b());\n",
        "it([[1]], 'x', () => a()); it([[2]], 'y', () => b());\n",
    ),
    "same_file_function_called.test.js": (
        "function helper() {}\nit.each([1])('x', () => {\n  helper();\n});\n",
        "function helper() {}\nit([[1]], 'x', () => {\n  helper();\n});\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_each_table_gives_the_same_graph_as_its_twin(tmp_path, name):
    each_table, twin = TWIN_CASES[name]

    assert graph_rows(tmp_path / "each_table", name, each_table) == graph_rows(
        tmp_path / "twin", name, twin
    )


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "plain_test.test.js": "it('x', () => {\n  run();\n});\n",
    "each_outside_a_test_file.js": "it.each([1])('x', () => {\n  run();\n});\n",
    "each_without_an_outer_call.test.js": "const table = it.each([1]);\n",
    # `.each` elsewhere in the file, so the file is read; `it.only(t)(…)` is still not a table.
    "modifier_that_is_not_each.test.js": (
        "const each = cases.each;\nit.only([1])('x', () => {\n  run();\n});\n"
    ),
}

# Shapes that look like an each table but are not a test runner's.
FALSE_POSITIVE_CASES = {
    "each_of_another_object.test.js": "cases.each([1])('x', () => {\n  run();\n});\n",
    "imported_each_function.test.js": "each([1])('x', () => {\n  run();\n});\n",
    "jquery_each.test.js": "$('li').each((i) => {\n  run(i);\n});\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_runner_each_tables_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    other_rules = tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)
    monkeypatch.setattr(javascript, "RULES", other_rules)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


def test_nodes_and_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "f.test.js", """\
        describe('d', () => {
          it.each(makeCases())('x', () => {
            run();
          });
        });
    """)

    tagged_nodes = {n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    tagged_edges = {
        (e.kind, e.source.rsplit("::", 1)[-1], e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged_nodes == {"it:x@L2"}
    assert tagged_edges == {
        ("CONTAINS", "describe:d@L1", "it:x@L2"),
        ("CALLS", "it:x@L2", "makeCases"),
        ("TESTED_BY", "makeCases", "it:x@L2"),
        ("CALLS", "it:x@L2", "run"),
        ("TESTED_BY", "run", "it:x@L2"),
    }
