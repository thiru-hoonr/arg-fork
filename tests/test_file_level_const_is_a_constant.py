"""A ``const`` declared directly in a JavaScript or TypeScript file is a Constant node.

Origin: fork rule ``file-level-constants`` (crg-fork, branch ``fork/rules``), spec
``lab/notes/2026-11-25-constants-spec.md``. crg 2.4.0 has no Constant kind, so there is no twin
for the node itself: its fields and its CONTAINS edge come from the spec, and the identity, lines
and edge crg gives the nearest shape, a file-level Function written ``export const f = () => {}``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from textwrap import dedent
from typing import NamedTuple

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules._rule import Rule

RULE_NAME = "file-level-constants"
RULE_ENTRY = "add_file_level_constants"


class ConstantRow(NamedTuple):
    """What a test checks of one Constant."""

    name: str
    line_start: int
    line_end: int
    value_shape: str
    exported: bool


class Identity(NamedTuple):
    """A node's identity and lines, with paths relative to its directory."""

    qualified_name: str
    name: str
    line_start: int
    line_end: int
    language: str
    parent_name: str | None
    is_test: bool


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Write *source* to *directory*/*name* and parse it with crg and the active fork rules."""
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def constants(nodes: list[NodeInfo]) -> list[ConstantRow]:
    """Each Constant of *nodes*, sorted by name."""
    return sorted(
        ConstantRow(n.name, n.line_start, n.line_end, n.extra["value_shape"], n.extra["exported"])
        for n in nodes
        if n.kind == "Constant"
    )


def rules_without_this_one() -> tuple[Rule, ...]:
    """Every fork rule but this one, so a test sees only what this rule changes."""
    return tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    """Every node and edge crg makes of *source*, as sortable rows with relative paths."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (
            n.kind, n.name.replace(root, ""), n.line_start, n.line_end,
            n.parent_name, n.params, n.return_type, n.is_test,
            # A comment's `enclosing` is a qualified name, so it holds the directory too.
            repr(sorted(n.extra.items())).replace(root, ""),
        )
        for n in nodes
    )
    edge_rows = sorted(
        (e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line, e.extra)
        for e in edges
    )
    return node_rows, edge_rows


def identity_and_edge(
    directory: Path, name: str, source: str, kind: str,
) -> tuple[Identity, list[tuple[str, str, int]]]:
    """The identity of the node of *kind* named ``C`` in *source*, and its CONTAINS edges."""
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    [node] = [n for n in nodes if n.kind == kind and n.name == "C"]
    qualified_name = CodeParser(directory)._node_qualified(node)
    contains = [
        (e.source.replace(root, ""), e.target.replace(root, ""), e.line)
        for e in edges
        if e.kind == "CONTAINS" and e.target == qualified_name
    ]
    identity = Identity(
        qualified_name.replace(root, ""), node.name, node.line_start, node.line_end,
        node.language, node.parent_name, node.is_test,
    )
    return identity, contains


# --- positive: the identity, lines and CONTAINS edge of crg's Function for the same statement ---

# Each case: a constant, then its twin with a function value on the same lines, which crg stores
# as a Function. The Constant must have the Function's qualified name, parent, lines and edge.
TWIN_CASES = {
    "exported.ts": (
        "export const C = 1;\n",
        "export const C = () => {};\n",
    ),
    "not_exported.js": (
        "const C = 'x';\n",
        "const C = () => {};\n",
    ),
    "multiline.ts": (
        "export const C = {\n  a: 1,\n};\n",
        "export const C = () => {\n  a(1);\n};\n",
    ),
    "after_other_code.js": (
        "import x from 'x';\n\nfunction g() {}\nconst C = [1, 2];\n",
        "import x from 'x';\n\nfunction g() {}\nconst C = () => {};\n",
    ),
    "second_in_a_two_line_statement.ts": (
        "const A = () => {},\n  C = 2;\n",
        "const A = () => {},\n  C = () => {};\n",
    ),
    "typed.ts": (
        "export const C: number = 1;\n",
        "export const C: () => void = () => {};\n",
    ),
    # crg marks every node of a test file is_test after the rules run (#1014), the twin as well.
    "in_a_test_file.test.js": (
        "const C = [{ a: 1 }];\n",
        "const C = () => {};\n",
    ),
    "jsx.jsx": (
        "export const C = <div />;\n",
        "export const C = () => <div />;\n",
    ),
    "tsx.tsx": (
        "export const C = <div />;\n",
        "export const C = () => <div />;\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_constant_has_the_identity_lines_and_edge_of_its_function_twin(tmp_path, monkeypatch, name):
    constant_source, function_source = TWIN_CASES[name]

    constant = identity_and_edge(tmp_path / "constant", name, constant_source, "Constant")
    monkeypatch.setattr(javascript, "RULES", ())
    function = identity_and_edge(tmp_path / "function", name, function_source, "Function")

    assert constant == function


def test_constant_node_has_the_fields_the_spec_gives(tmp_path):
    nodes, _ = parse(tmp_path, "limits.ts", "export const MAX = 10;\n")

    [constant] = [n for n in nodes if n.kind == "Constant"]
    assert constant == NodeInfo(
        kind="Constant",
        name="MAX",
        file_path=(tmp_path / "limits.ts").as_posix(),
        line_start=1,
        line_end=1,
        language="typescript",
        parent_name=None,
        is_test=False,
        extra={"fork_rule": RULE_NAME, "value_shape": "literal", "exported": True},
    )


# --- positive: the value shape, written by hand from the reference's valueKind() ---

VALUE_SHAPES = {
    "const A = 'x';": "literal",
    "const A = 10;": "literal",
    "const A = 10n;": "literal",
    "const A = -1;": "literal",
    "const A = !0;": "literal",
    "const A = true;": "literal",
    "const A = false;": "literal",
    "const A = null;": "literal",
    "const A = /a+/g;": "literal",
    "const A = `plain`;": "literal",
    "const A = (1);": "literal",
    "const A = (/* one */ 1);": "literal",
    "const A = `a${b}`;": "template",
    "const A = { a: 1 };": "object",
    "const A = { a: 1 } satisfies T;": "object",
    "const A = [1, 2];": "array",
    "const A = <T[]>[];": "array",
    "const A = { a: 1 } as const;": "as_const",
    "const A = ['a'] as const;": "as_const",
    "const A = f();": "call",
    "const A = a.b.c();": "call",
    "const A = tag`x`;": "call",
    "const A = import('x');": "call",
    "const A = memo(Component);": "call",
    "const A = memo();": "call",
    "const A = loader.require('x');": "call",
    "const A = new Map();": "new",
    "const A = b;": "reference",
    "const A = b.c;": "reference",
    "const A = b[0];": "reference",
    "const A = b!;": "reference",
    "const A = b as T;": "reference",
    "const A = undefined;": "reference",
    "const A = a + b;": "expression",
    "const A = a ? b : c;": "expression",
    "const A = await f();": "expression",
    "const A = await b;": "expression",
    "const A = typeof b;": "expression",
    "const A = void 0;": "expression",
    "const A = -b;": "expression",
    "const A = this;": "expression",
    "const A = import.meta;": "expression",
    # The reference unwraps `satisfies` but stops at `as const`, which is neither shape.
    "const A = b as const satisfies T;": "expression",
    "const A;": "none",
    "const { A } = b;": "destructured",
    "const [A] = b;": "destructured",
    # A destructured binding is "destructured" whatever its value, even a function.
    "const { A } = () => {};": "destructured",
}


@pytest.mark.parametrize("statement", sorted(VALUE_SHAPES))
def test_constant_records_the_shape_of_its_value(tmp_path, statement):
    nodes, _ = parse(tmp_path, "shapes.ts", statement + "\n")

    assert [constant.value_shape for constant in constants(nodes)] == [VALUE_SHAPES[statement]]


def test_constant_records_whether_its_statement_is_exported(tmp_path):
    nodes, _ = parse(tmp_path, "both.js", "export const A = 1;\nconst B = 2;\n")

    assert [(constant.name, constant.exported) for constant in constants(nodes)] == [
        ("A", True), ("B", False),
    ]


# --- positive: one node per bound name, each with its statement's lines ---

BOUND_NAMES = {
    "two_declarators.js": (
        "const A = 1, B = { b: 2 };\n",
        [("A", 1, 1, "literal", False), ("B", 1, 1, "object", False)],
    ),
    "two_declarators_on_two_lines.js": (
        "export const A = 1,\n  B = 2;\n",
        [("A", 1, 2, "literal", True), ("B", 1, 2, "literal", True)],
    ),
    "object_pattern.js": (
        "const { a, b: c, d = 1, ...rest } = f();\n",
        [
            ("a", 1, 1, "destructured", False),
            ("c", 1, 1, "destructured", False),
            ("d", 1, 1, "destructured", False),
            ("rest", 1, 1, "destructured", False),
        ],
    ),
    "array_pattern.js": (
        "const [a, , [b], c = 2, ...rest] = list;\n",
        [
            ("a", 1, 1, "destructured", False),
            ("b", 1, 1, "destructured", False),
            ("c", 1, 1, "destructured", False),
            ("rest", 1, 1, "destructured", False),
        ],
    ),
    "nested_pattern.ts": (
        "export const {\n  a: { b },\n  c: [d],\n} = config;\n",
        [("b", 1, 4, "destructured", True), ("d", 1, 4, "destructured", True)],
    ),
    "default_is_not_bound.js": (
        "const { a = fallback } = o;\n",
        [("a", 1, 1, "destructured", False)],
    ),
    "a_const_beside_a_function.js": (
        "const A = 1, f = () => {};\n",
        [("A", 1, 1, "literal", False)],
    ),
    "comment_between_declarators.js": (
        "const A = 1, /* and */ B = 2;\n",
        [("A", 1, 1, "literal", False), ("B", 1, 1, "literal", False)],
    ),
    "a_const_beside_a_require.js": (
        "const fs = require('fs'), A = fs.x;\n",
        [("A", 1, 1, "reference", False)],
    ),
    "beside_exports_with_no_declaration.js": (
        "const A = 1;\nexport { A };\nexport default A;\n",
        [("A", 1, 1, "literal", False)],
    ),
    "statement_with_a_comment_above.js": (
        "/** The limit. */\nconst A = 1;\n",
        [("A", 2, 2, "literal", False)],
    ),
}


@pytest.mark.parametrize("name", sorted(BOUND_NAMES))
def test_each_name_a_file_level_const_binds_is_a_constant(tmp_path, name):
    source, expected = BOUND_NAMES[name]

    nodes, _ = parse(tmp_path, name, source)

    assert constants(nodes) == expected


def test_every_file_level_const_in_a_file_is_a_constant(tmp_path):
    source = """\
        import { x } from 'x';
        export const ROUTES = [
          { path: '/' },
        ];
        let counter = 0;
        const app = express();
        function start() {
          const port = 80;
        }
        export const { a, b } = x;
    """

    nodes, _ = parse(tmp_path, "app.js", source)

    assert constants(nodes) == [
        ("ROUTES", 2, 4, "array", True),
        ("a", 10, 10, "destructured", True),
        ("app", 6, 6, "call", False),
        ("b", 10, 10, "destructured", True),
    ]


# --- unchanged: values crg already stores as a Function, a Class or an import binding ---

STORED_BY_CRG = {
    "arrow.js": "export const f = () => {};\n",
    "function.js": "const f = function () {};\n",
    "generator.js": "const f = function* () {};\n",
    # crg stores no Function for these two; the reference counts them as function values, so
    # they belong to the Function rules, not to this one.
    "arrow_in_parentheses.js": "const f = (() => {});\n",
    "arrow_cast.ts": "const f = (() => {}) as Handler;\n",
    "memo.jsx": "const C = memo(() => <div />);\n",
    "react_memo.jsx": "const C = React.memo(function C() { return <div />; });\n",
    "forward_ref.jsx": "const C = forwardRef((props, ref) => <div ref={ref} />);\n",
    "use_callback.js": "const f = useCallback(() => {}, []);\n",
    "memo_of_a_cast_function.tsx": "const C = memo((() => <div />) as FC);\n",
    "memo_with_a_comment.jsx": "const C = memo(/* view */ () => <div />);\n",
    "class_expression.js": "const C = class {};\n",
    "require.js": "const fs = require('fs');\n",
    "require_destructured.js": "const { readFile } = require('fs');\n",
    "require_member.js": "const join = require('path').join;\n",
    "require_in_parentheses_member.js": "const join = (require('path')).join;\n",
    "require_by_name.js": "const plugin = require(name);\n",
    "await_import.js": "const m = await import('./m.js');\n",
    "await_import_with_a_comment.js": "const m = await /* lazy */ import('./m.js');\n",
}


@pytest.mark.parametrize("name", sorted(STORED_BY_CRG))
def test_values_crg_already_stores_are_left_as_crg_makes_them(tmp_path, monkeypatch, name):
    source = STORED_BY_CRG[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    monkeypatch.setattr(javascript, "RULES", rules_without_this_one())
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


# --- false positive: declarations that look like a file-level const and are not one ---

NOT_FILE_LEVEL_CONSTS = {
    "let.js": "let A = 1;\n",
    "var.js": "var A = 1;\n",
    "exported_let.js": "export let A = 1;\n",
    "inside_a_function.js": "function f() {\n  const A = 1;\n}\n",
    "inside_an_arrow.js": "const f = () => {\n  const A = 1;\n};\n",
    "inside_a_block.js": "{\n  const A = 1;\n}\n",
    "inside_an_if.js": "if (x) {\n  const A = 1;\n}\n",
    "for_of.js": "for (const a of list) {}\n",
    "inside_a_class.ts": "class K {\n  static readonly A = 1;\n}\n",
    "namespace_member.ts": "namespace N {\n  export const A = 1;\n}\n",
    "declare.ts": "declare const A: number;\n",
    "exported_declare.ts": "export declare const A: number;\n",
    "const_enum.ts": "export const enum E {\n  A = 1,\n}\n",
    "declaration_file.d.ts": "export const A: number;\nconst B = 1;\n",
    "module_declaration_file.d.mts": "export const A: number;\n",
    "commonjs_declaration_file.d.cts": "export const A: number;\n",
    "declaration_file_of_another_extension.d.css.ts": "export const A: string;\n",
    "a_string_that_says_const.js": "f('const A = 1');\n",
}


@pytest.mark.parametrize("name", sorted(NOT_FILE_LEVEL_CONSTS))
def test_declarations_that_are_not_file_level_consts_are_unchanged(tmp_path, monkeypatch, name):
    source = NOT_FILE_LEVEL_CONSTS[name]

    with_rules = graph_rows(tmp_path / "with_rules", name, source)
    monkeypatch.setattr(javascript, "RULES", rules_without_this_one())
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rules == without_rule


def test_a_file_with_no_const_is_unchanged(tmp_path, monkeypatch):
    source = "let a = 1;\nfunction f() { return a; }\n"

    with_rules = graph_rows(tmp_path / "with_rules", "plain.js", source)
    monkeypatch.setattr(javascript, "RULES", rules_without_this_one())
    without_rule = graph_rows(tmp_path / "without_rule", "plain.js", source)

    assert with_rules == without_rule


def test_minified_bundle_keeps_no_constant(tmp_path):
    bundle = "const A = 1;\n" + "var f = " + "a=>" * 120 + "0;\n"

    nodes, edges = parse(tmp_path, "bundle.js", bundle)

    assert [n.kind for n in nodes] == ["File"]
    assert edges == []


# --- tag: what the rule adds names the rule ---


def test_constants_and_their_edges_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "tags.js", "const A = 1;\nconst f = () => {};\n")

    tagged_nodes = {(n.kind, n.name) for n in nodes if n.extra.get("fork_rule") == RULE_NAME}
    tagged_edges = {
        (e.kind, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert (tagged_nodes, tagged_edges) == ({("Constant", "A")}, {("CONTAINS", "A")})


# --- the stored graph ---


def build(directory: Path) -> sqlite3.Connection:
    """Build *directory*'s graph and open it for reading."""
    graph_dir = directory / ".code-review-graph"
    graph_dir.mkdir()
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(directory, store)
    return sqlite3.connect(graph_dir / "graph.db")


def test_constant_is_stored_with_its_kind_and_extra(tmp_path):
    (tmp_path / "limits.ts").write_text("export const MAX = { a: 1 } as const;\n")

    graph = build(tmp_path)

    rows = graph.execute(
        "SELECT kind, name, qualified_name, json_extract(extra, '$.value_shape'), "
        "json_extract(extra, '$.exported') FROM nodes WHERE kind = 'Constant'"
    ).fetchall()
    assert rows == [
        ("Constant", "MAX", f"{(tmp_path / 'limits.ts').as_posix()}::MAX", "as_const", 1)
    ]


def test_constant_named_like_a_type_keeps_both_nodes_and_the_type_keeps_its_name(tmp_path):
    path = (tmp_path / "status.ts").as_posix()
    (tmp_path / "status.ts").write_text(
        "export type Status = 'on' | 'off';\nexport const Status = { ON: 'on' };\n"
    )

    graph = build(tmp_path)

    nodes = graph.execute(
        "SELECT kind, qualified_name FROM nodes WHERE name = 'Status' ORDER BY line_start"
    ).fetchall()
    contained = graph.execute(
        "SELECT target_qualified FROM edges WHERE kind = 'CONTAINS' AND line = 2"
    ).fetchall()
    [(type_kind, type_name), (constant_kind, constant_name)] = nodes
    assert (type_kind, type_name) == ("Class", f"{path}::Status")
    assert constant_kind == "Constant"
    assert constant_name.startswith(f"{path}::Status:S")
    assert contained == [(constant_name,)]
