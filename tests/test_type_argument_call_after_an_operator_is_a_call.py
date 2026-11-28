"""``await q<T>(1)`` and ``styled.div<T>`…``` call ``q`` and ``div``: they get crg's CALLS edges.

Origin: fork rule ``type-argument-calls`` (crg-fork, finding SYN-F-663). tree-sitter-typescript
misreads two shapes of call with type arguments, and crg finds no callee name in what it reads:

- after a prefix operator, ``await q<T>(1)`` is read as ``(await q)<T>(1)``; the same for ``!``,
  ``-``, ``+``, ``~``, ``typeof``, ``void`` and ``delete``;
- on a tagged template, ``styled.div<T>`…``` is read as a parse error (a missing ``!``).

The twins are the same file with the call in parentheses, ``await (q<T>(1))``, and the template
in parentheses, ``styled.div<T>(`…`)``, with the rule switched off: crg reads both, and its edges
for the twin are the edges the original must get. Parentheses change no call, and a tag runs as a
function of its template.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.type_argument_calls import (
    add_misparsed_type_argument_calls,
)

RULE_NAME = "type-argument-calls"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.parent_name, n.is_test)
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


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(
        rule for rule in javascript.RULES if rule is not add_misparsed_type_argument_calls
    )
    monkeypatch.setattr(javascript, "RULES", others)


def in_function(body: str) -> str:
    """*body* as the statements of an exported async function ``f``, from line 2."""
    return f"export async function f() {{\n{body}}}\n"


# Each case: the misread call, then its twin.
TWIN_CASES = {
    "await.ts": (
        in_function("  await q<Foo>(1);\n"),
        in_function("  await (q<Foo>(1));\n"),
    ),
    "await_member.ts": (
        in_function("  await this.db.query<{ a: 1 }>('s');\n"),
        in_function("  await (this.db.query<{ a: 1 }>('s'));\n"),
    ),
    # The misread call is the first of a chain; the calls after it are read right.
    "await_first_in_a_chain.ts": (
        in_function("  await knex<Row>('t').where(1);\n"),
        in_function("  await (knex<Row>('t')).where(1);\n"),
    ),
    "await_with_arguments_on_later_lines.ts": (
        in_function("  const r = await q<Foo>(\n    1,\n    2,\n  );\n"),
        in_function("  const r = await (q<Foo>(\n    1,\n    2,\n  ));\n"),
    ),
    "await_with_type_arguments_on_later_lines.ts": (
        in_function("  await q<\n    Foo\n  >(1);\n"),
        in_function("  await (q<\n    Foo\n  >(1));\n"),
    ),
    "not.ts": (
        in_function("  if (!isObject<Foo>(y)) return;\n"),
        in_function("  if (!(isObject<Foo>(y))) return;\n"),
    ),
    "minus.ts": (
        in_function("  return -num<Foo>(y);\n"),
        in_function("  return -(num<Foo>(y));\n"),
    ),
    "plus.ts": (
        in_function("  return +num<Foo>(y);\n"),
        in_function("  return +(num<Foo>(y));\n"),
    ),
    "tilde.ts": (
        in_function("  return ~num<Foo>(y);\n"),
        in_function("  return ~(num<Foo>(y));\n"),
    ),
    "typeof.ts": (
        in_function("  return typeof get<Foo>(y);\n"),
        in_function("  return typeof (get<Foo>(y));\n"),
    ),
    "void.ts": (in_function("  void run<Foo>(y);\n"), in_function("  void (run<Foo>(y));\n")),
    "delete.ts": (
        in_function("  delete find<Foo>(y).k;\n"),
        in_function("  delete (find<Foo>(y)).k;\n"),
    ),
    "two_operators.ts": (
        in_function("  return !await check<Foo>(y);\n"),
        in_function("  return !await (check<Foo>(y));\n"),
    ),
    "inside_jsx_file.tsx": (
        "export const App = async () => {\n  await load<Foo>(1);\n  return <div />;\n};\n",
        "export const App = async () => {\n  await (load<Foo>(1));\n  return <div />;\n};\n",
    ),
    "at_file_level.ts": (
        "await load<Foo>(1);\nexport {};\n",
        "await (load<Foo>(1));\nexport {};\n",
    ),
    # The fork's object-property rule adds `play` and gives it the calls inside it, these too.
    "inside_an_object_property_function.ts": (
        "export const story = {\n  play: async () => {\n    await load<Foo>(1);\n  },\n};\n",
        "export const story = {\n  play: async () => {\n    await (load<Foo>(1));\n  },\n};\n",
    ),
    # crg gives a call made in a test the reverse TESTED_BY edge too.
    "in_a_test.test.ts": (
        "it('loads', async () => {\n  await load<Foo>(1);\n});\n",
        "it('loads', async () => {\n  await (load<Foo>(1));\n});\n",
    ),
    "tagged_template.ts": (
        "export const Box = styled.div<{ a: 1 }>`color: red;`;\n",
        "export const Box = styled.div<{ a: 1 }>(`color: red;`);\n",
    ),
    "tagged_template_type_on_later_lines.tsx": (
        "export const Box = styled.div<{\n  a: 1;\n}>`\n  color: red;\n`;\nexport const n = f();\n",
        "export const Box = styled.div<{\n  a: 1;\n}>(`\n  color: red;\n`);\n"
        "export const n = f();\n",
    ),
    # The twin keeps the type: crg reads the names used in it as it does in any type argument.
    "tagged_template_with_an_imported_type.tsx": (
        "import { Tone } from './tone';\nexport const Box = styled.div<{ tone: Tone }>`c`;\n",
        "import { Tone } from './tone';\nexport const Box = styled.div<{ tone: Tone }>(`c`);\n",
    ),
    # A `!` written in the source: the template is a call too.
    "tagged_template_after_a_written_bang.ts": (
        "export const Box = styled.div!<{ a: 1 }>`c`;\n",
        "export const Box = styled.div!<{ a: 1 }>(`c`);\n",
    ),
    "tagged_template_on_a_call.tsx": (
        "export const Box = styled(Button)<{ a: 1 }>`color: red;`;\n",
        "export const Box = styled(Button)<{ a: 1 }>(`color: red;`);\n",
    ),
    "both_shapes_in_one_file.ts": (
        "export const Box = styled.div<{ a: 1 }>`c`;\n" + in_function("  await q<Foo>(1);\n"),
        "export const Box = styled.div<{ a: 1 }>(`c`);\n" + in_function("  await (q<Foo>(1));\n"),
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_misread_call_gives_the_same_graph_as_its_twin(tmp_path, monkeypatch, name):
    misread, twin = TWIN_CASES[name]

    with_rule = graph_rows(tmp_path / "misread", name, misread)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected


# Shapes the rule must leave exactly as crg makes them: crg already reads them right.
UNCHANGED_CASES = {
    "no_operator.ts": in_function("  q<Foo>(1);\n"),
    "operator_without_type_arguments.ts": in_function("  await q(1);\n"),
    "already_in_parentheses.ts": in_function("  await (q<Foo>(1));\n"),
    "tagged_template_without_type_arguments.ts": "export const Box = styled.div`c`;\n",
    # The JavaScript grammar has no type arguments: `q < Foo > (1)` is two comparisons there.
    "javascript.js": "export async function f() {\n  await q < Foo > (1);\n}\n",
    # `yield` and `...` are not read as part of the callee.
    "yield.ts": "export function* f() {\n  yield q<Foo>(1);\n}\n",
    "spread.ts": in_function("  use(...q<Foo>(1));\n"),
    # Known limit: with a plain name as the type, tree-sitter reads two comparisons,
    # `styled.div < P > `c``, which no syntax tells apart from real ones; left as crg reads it.
    "tagged_template_with_a_named_type.ts": "export const Box = styled.div<P>`c`;\n",
    # A file with another parse error is left as crg parsed it.
    "other_parse_error.ts": in_function("  await q<Foo>(1);\n  return (;\n"),
}

# Shapes that look like the misread calls but are not.
FALSE_POSITIVE_CASES = {
    "comparisons.ts": in_function("  return !a < b && c > (d);\n"),
    "in_a_comment.ts": "// await q<Foo>(1)\nexport const x = 1;\n",
    "in_a_string.ts": "export const s = 'await q<Foo>(1)';\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_crg_reads_right_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


def test_a_javascript_file_logs_no_rule_failure(tmp_path, caplog):
    # The JavaScript grammar has no `type_arguments`, so the rule's query cannot compile for it.
    with caplog.at_level(logging.WARNING, logger="code_review_graph.rules"):
        parse(tmp_path, "a.js", "export async function f() {\n  await q < Foo > (1);\n}\n")

    messages = [record.getMessage() for record in caplog.records]
    failures = [message for message in messages if "add_misparsed_type_argument_calls" in message]
    assert failures == []


def test_edges_the_rule_adds_name_the_rule(tmp_path):
    source = in_function("  g();\n  await q<Foo>(1);\n")

    _, edges = parse(tmp_path, "a.ts", source)

    tagged = {(e.kind, e.line, e.target) for e in edges if e.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("CALLS", 3, "q")}
