"""A method that only shares a runner's name, ``/a/.test(s)``, is a call, not a test block.

Origin: SYN-F-585; fork rule ``runner-named-methods`` (crg-fork, branch ``fork/rules``). In a test
file crg stores any call whose callee ends in a runner's name as a test block: ``/a/.test(s)`` on
line 2 becomes ``test@L2``, which takes the calls in its arguments and gives no CALLS edge for
``test`` itself. The twin of every case here is the same code with the method renamed
``test_twin``, which crg stores as a plain call; its graph, with ``_twin`` read away, is the
expected graph.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript

RULE_NAME = "runner-named-methods"
RULE_ENTRY = "store_runner_named_methods_as_calls"
# The twin's method names end in this; no other name in these cases does.
TWIN_SUFFIX = "_twin"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[str], list[str]]:
    """Every node and edge as a plain row; the rule's own tag is left out, the twin has none."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        repr((
            n.kind, n.name, n.line_start, n.line_end, n.parent_name, n.params, n.return_type,
            n.is_test, sorted((k, v) for k, v in n.extra.items() if k != "fork_rule"),
        )).replace(root, "")
        for n in nodes
    )
    # A call's extra says how crg read it (`member_call`, `receiver`), so it is compared too.
    edge_rows = sorted(
        repr((
            e.kind, e.source, e.target, e.line,
            sorted((k, v) for k, v in e.extra.items() if k != "fork_rule"),
        )).replace(root, "")
        for e in edges
    )
    return node_rows, edge_rows


def without_twin_suffix(rows: list[str]) -> list[str]:
    """*rows* with each twin name read as the runner's name it stands for."""
    return sorted(row.replace(TWIN_SUFFIX, "") for row in rows)


# Each case: the call crg takes for a test block, then its twin with the method renamed.
TWIN_CASES = {
    "regex_literal_in_a_test.test.js": (
        "it('x', () => {\n  if (/a/.test(s)) run(s);\n});\n",
        "it('x', () => {\n  if (/a/.test_twin(s)) run(s);\n});\n",
    ),
    "named_regex.test.js": (
        "const re = /a/;\nit('x', () => {\n  expect(re.test(s)).toBe(true);\n});\n",
        "const re = /a/;\nit('x', () => {\n  expect(re.test_twin(s)).toBe(true);\n});\n",
    ),
    "call_in_the_arguments.test.js": (
        "it('x', () => {\n  re.test(clean(s));\n});\n",
        "it('x', () => {\n  re.test_twin(clean(s));\n});\n",
    ),
    "at_file_level.test.js": (
        "const ok = /a/.test(name());\n",
        "const ok = /a/.test_twin(name());\n",
    ),
    "inside_a_function.test.js": (
        "function valid(s) {\n  return /a/.test(s);\n}\n",
        "function valid(s) {\n  return /a/.test_twin(s);\n}\n",
    ),
    "mocha_hooks_called_in_a_hook.test.js": (
        "const mochaHooks = {};\nbeforeAll(async () => {\n  await mochaHooks.beforeAll();\n});\n",
        "const mochaHooks = {};\n"
        "beforeAll(async () => {\n  await mochaHooks.beforeAll_twin();\n});\n",
    ),
    "hook_of_another_object_given_a_function.test.js": (
        "mochaHooks.afterEach(() => {\n  cleanup();\n});\n",
        "mochaHooks.afterEach_twin(() => {\n  cleanup();\n});\n",
    ),
    "optional_call.test.ts": (
        "async function play(meta, context) {\n  await meta.beforeEach?.(context);\n}\n",
        "async function play(meta, context) {\n  await meta.beforeEach_twin?.(context);\n}\n",
    ),
    # Zod's `.describe('…')` has a description, so crg names the block `describe:The id@L2`.
    "zod_describe.test.ts": (
        "const schema = z.object({\n  id: z.string().describe('The id'),\n});\n",
        "const schema = z.object({\n  id: z.string().describe_twin('The id'),\n});\n",
    ),
    # With no plain receiver crg resolves the name in the file: here, to the function `test`.
    "same_file_function_of_the_name.test.js": (
        "function test() {}\nit('x', () => {\n  /a/.test(s);\n});\n",
        "function test_twin() {}\nit('x', () => {\n  /a/.test_twin(s);\n});\n",
    ),
    # With a plain receiver the name stays as written, though the file defines a function `test`.
    "receiver_beside_a_same_file_function.test.js": (
        "function test() {}\nit('x', () => {\n  re.test(s);\n});\n",
        "function test_twin() {}\nit('x', () => {\n  re.test_twin(s);\n});\n",
    ),
    # `re.test` is a function assigned in the file; crg links the call to it by its member path.
    "member_assigned_function.test.js": (
        "const re = {};\nre.test = function () {};\nit('x', () => {\n  re.test(s);\n});\n",
        "const re = {};\n"
        "re.test_twin = function () {};\nit('x', () => {\n  re.test_twin(s);\n});\n",
    ),
    # A `this` receiver names a method of the class around the call.
    "this_receiver_in_a_class.test.js": (
        "class Page {\n  run() {\n    this.test();\n  }\n}\n",
        "class Page {\n  run() {\n    this.test_twin();\n  }\n}\n",
    ),
    # A typed receiver names the method of its type.
    "typed_receiver.test.ts": (
        "class Matcher { test(s) {} }\n"
        "it('x', () => {\n  const m: Matcher = new Matcher();\n  m.test('a');\n});\n",
        "class Matcher { test_twin(s) {} }\n"
        "it('x', () => {\n  const m: Matcher = new Matcher();\n  m.test_twin('a');\n});\n",
    ),
    "one_inside_another.test.js": (
        "it('x', () => {\n  /a/.test(String(/b/.test(s)));\n});\n",
        "it('x', () => {\n  /a/.test_twin(String(/b/.test_twin(s)));\n});\n",
    ),
    "two_on_one_line.test.js": (
        "it('x', () => /a/.test(s) && /b/.test(t));\n",
        "it('x', () => /a/.test_twin(s) && /b/.test_twin(t));\n",
    ),
    "inside_an_each_table.test.js": (
        "describe('d', () => {\n  it.each([1])('x', (s) => {\n    /a/.test(s);\n  });\n});\n",
        "describe('d', () => {\n  it.each([1])('x', (s) => {\n    /a/.test_twin(s);\n  });\n});\n",
    ),
    "test_block_inside.test.js": (
        "mochaHooks.beforeAll(() => {\n  it('x', () => run());\n});\n",
        "mochaHooks.beforeAll_twin(() => {\n  it('x', () => run());\n});\n",
    ),
    "named_function_inside.test.js": (
        "mochaHooks.beforeAll(function setup() {\n  g();\n});\n",
        "mochaHooks.beforeAll_twin(function setup() {\n  g();\n});\n",
    ),
    # The callback-parameter rule gives `run` to the block around `i => …`: not this one.
    "bare_parameter_callback_inside.test.js": (
        "mochaHooks.beforeAll(() => items.forEach(i => run(i)));\n",
        "mochaHooks.beforeAll_twin(() => items.forEach(i => run(i)));\n",
    ),
    # The object-property rule takes `fetch` from the block around `load`: not this one.
    "object_property_function_inside.test.js": (
        "mochaHooks.beforeAll(() => {\n  const api = { load: () => fetch() };\n  use(api);\n});\n",
        "mochaHooks.beforeAll_twin(() => {\n"
        "  const api = { load: () => fetch() };\n  use(api);\n});\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_method_named_like_a_runner_gives_the_twins_graph(tmp_path, name):
    runner_named, twin = TWIN_CASES[name]

    nodes, edges = graph_rows(tmp_path / "runner_named", name, runner_named)
    twin_nodes, twin_edges = graph_rows(tmp_path / "twin", name, twin)

    assert (nodes, edges) == (without_twin_suffix(twin_nodes), without_twin_suffix(twin_edges))


def test_imported_name_resolves_as_in_the_twin(tmp_path):
    # With no plain receiver crg resolves the name through the file's imports.
    runner_named = "import { test } from './matchers';\nit('x', () => {\n  /a/.test(s);\n});\n"
    twin = "import { test_twin } from './matchers';\nit('x', () => {\n  /a/.test_twin(s);\n});\n"
    for directory, method in (("runner_named", "test"), ("twin", "test_twin")):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "matchers.js").write_text(f"export function {method}() {{}}\n")

    nodes, edges = graph_rows(tmp_path / "runner_named", "imported.test.js", runner_named)
    twin_nodes, twin_edges = graph_rows(tmp_path / "twin", "imported.test.js", twin)

    assert (nodes, edges) == (without_twin_suffix(twin_nodes), without_twin_suffix(twin_edges))


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "plain_test.test.js": "describe('d', () => {\n  it('x', () => {\n    run();\n  });\n});\n",
    "regex_outside_a_test_file.js": "const ok = /a/.test(s);\n",
    # A plain `test` is a runner's syntax; telling a local function from it is not this rule's job.
    "local_function_named_test.test.js": (
        "async function test() {}\nasync function f() {\n  await test();\n}\n"
    ),
    "method_not_named_like_a_runner.test.js": "it('x', () => {\n  /a/.exec(s);\n});\n",
}

# Shapes that look like a runner-named method but are a runner's own property.
FALSE_POSITIVE_CASES = {
    "playwright_describe.test.ts": (
        "test.describe('d', () => {\n"
        "  test.beforeEach(() => setup());\n"
        "  test('x', () => run());\n"
        "});\n"
    ),
    "property_of_a_modified_runner.test.ts": "test.only.describe('d', () => {\n  run();\n});\n",
    "modifier_on_a_runner.test.js": "it.only('x', () => {\n  run();\n});\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_runner_named_methods_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    other_rules = tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)
    monkeypatch.setattr(javascript, "RULES", other_rules)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "f.test.js", """\
        describe('d', () => {
          if (/a/.test(clean(s))) run();
        });
    """)

    tagged_nodes = {n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    tagged_edges = {
        (e.kind, e.source.rsplit("::", 1)[-1], e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged_nodes == set()  # the rule only removes a node
    assert tagged_edges == {
        ("CALLS", "describe:d@L1", "test"),
        ("TESTED_BY", "test", "describe:d@L1"),
        ("CALLS", "describe:d@L1", "clean"),
        ("TESTED_BY", "clean", "describe:d@L1"),
    }
