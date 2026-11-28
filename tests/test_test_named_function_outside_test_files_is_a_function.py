"""A function named like a test, ``TestEmail``, is a Function when its file is not a test file.

Origin: SYN-F-586; fork rule ``test-named-functions`` (crg-fork, branch ``fork/rules``). crg calls
a function a test when its name matches ``^Test``, ``^test_`` or ``_test$``, conventions of Go,
Java and Python. No JavaScript runner finds tests by name, so outside a test file
``export const TestEmail = () => …`` is a component, which crg stores as a Test with TESTED_BY
edges from every call it makes. The twin of every case here is the same file with the name
changed so that no pattern matches (``TwinTestEmail``); crg stores that as a Function, and its
graph with ``Twin`` read away is the expected graph.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript

RULE_NAME = "test-named-functions"
RULE_ENTRY = "store_test_named_functions_as_functions"
# The twin's names carry this so that no test pattern matches them; no other name here does.
TWIN_MARK = "Twin"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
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


def without_twin_mark(rows: list[str]) -> list[str]:
    """*rows* with each twin name read as the test-like name it stands for."""
    return sorted(row.replace(TWIN_MARK, "") for row in rows)


# Each case: a file crg does not treat as a test file, then its twin with the names changed.
TWIN_CASES = {
    "emails/test-email.tsx": (
        "export const TestEmail = ({ locale }) => {\n  return render(locale);\n};\n"
        "function preview() {\n  return TestEmail({});\n}\n",
        "export const TwinTestEmail = ({ locale }) => {\n  return render(locale);\n};\n"
        "function preview() {\n  return TwinTestEmail({});\n}\n",
    ),
    "sections/testimonials.tsx": (
        "export function Testimonials() {\n  return carousel();\n}\n",
        "export function TwinTestimonials() {\n  return carousel();\n}\n",
    ),
    "db/connection.js": (
        "function test_connection() {\n  ping();\n}\n",
        "function Twintest_connection() {\n  ping();\n}\n",
    ),
    "db/smoke.js": (
        "function smoke_test() {\n  ping();\n}\n",
        "function smoke_testTwin() {\n  ping();\n}\n",
    ),
    "mail/mailer.ts": (
        "class Mailer {\n  TestSend(to: string) {\n    send(to);\n  }\n}\n",
        "class Mailer {\n  TwinTestSend(to: string) {\n    send(to);\n  }\n}\n",
    ),
    # The object-property rule adds this Function, and crg's name test makes it a Test.
    "api/client.js": (
        "const api = { TestLoad: () => fetch() };\n",
        "const api = { TwinTestLoad: () => fetch() };\n",
    ),
    "sections/nested.jsx": (
        "function TestPanel() {\n  function inner() {\n    a();\n  }\n  inner();\n}\n",
        "function TwinTestPanel() {\n  function inner() {\n    a();\n  }\n  inner();\n}\n",
    ),
    "sections/two.tsx": (
        "export function TestOne() {\n  return a();\n}\n"
        "export function TestTwo() {\n  return TestOne();\n}\n",
        "export function TwinTestOne() {\n  return a();\n}\n"
        "export function TwinTestTwo() {\n  return TwinTestOne();\n}\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_test_named_function_outside_test_files_gives_the_twins_graph(tmp_path, name):
    test_named, twin = TWIN_CASES[name]

    nodes, edges = graph_rows(tmp_path / "test_named", name, test_named)
    twin_nodes, twin_edges = graph_rows(tmp_path / "twin", name, twin)

    assert (nodes, edges) == (without_twin_mark(twin_nodes), without_twin_mark(twin_edges))


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "plain_function.tsx": "export function Panel() {\n  return a();\n}\n",
    "test_named_class.ts": "export class TestHttpRequestDTO {\n  id: string;\n}\n",
    # In a test file a `Test…` helper's kind is still an open decision: left as crg has it.
    "helper_in_a_test_file.test.tsx": (
        "const TestWrapper = ({ children }) => wrap(children);\n"
        "it('x', () => {\n  run();\n});\n"
    ),
    "helper_in_a_test_directory/__tests__/wrapper.tsx": (
        "export function TestWrapper() {\n  return wrap();\n}\n"
    ),
}

# Shapes that look like a test-named function outside test files but are real tests.
FALSE_POSITIVE_CASES = {
    # A runner's name is a test in a test file; crg checks it apart from the name patterns.
    "runner_named_property.stories.tsx": (
        "export default {\n  beforeEach() {\n    reset();\n  },\n};\n"
    ),
    "test_block.spec.ts": "describe('TestEmail', () => {\n  it('renders', () => render());\n});\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_test_named_functions_outside_test_files_are_unchanged(
    tmp_path, monkeypatch, name
):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    other_rules = tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)
    monkeypatch.setattr(javascript, "RULES", other_rules)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


def test_nodes_the_rule_changes_name_the_rule(tmp_path):
    nodes, _ = parse(tmp_path, "email.tsx", """\
        export const TestEmail = () => render();
        export function Footer() {
          return line();
        }
    """)

    tagged = {n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {"TestEmail"}  # the rule only changes nodes and drops edges
