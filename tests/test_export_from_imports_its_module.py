"""A re-export (``export { A } from './b'``) imports ``./b``: it gets the IMPORTS_FROM edge.

Origin: fork rule ``reexport-imports`` (crg-fork, branch ``fork/rules``). crg reads imports only
from ``import`` statements, so a barrel file made of re-exports looks as if it imports nothing.
The twin of every case is the same file with an import of the same module put in front of the
re-export, on the same line, and the rule switched off: crg's edge for that import is the edge
the re-export must get.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.reexports import add_reexport_imports
from code_review_graph.tools.build import build_or_update_graph

RULE_NAME = "reexport-imports"

# The module every case re-exports from.
B_TS = "export class A {}\nexport type C = number;\nexport default function d() {}\n"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "b.ts").write_text(B_TS)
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
    others = tuple(rule for rule in javascript.RULES if rule is not add_reexport_imports)
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the re-export, then its twin with an import of the same module in front of it.
TWIN_CASES = {
    "named.ts": (
        "export { A } from './b';\n",
        "import './b'; export { A } from './b';\n",
    ),
    "renamed.ts": (
        "export { A as B } from './b';\n",
        "import './b'; export { A as B } from './b';\n",
    ),
    "default.ts": (
        "export { default } from './b';\n",
        "import './b'; export { default } from './b';\n",
    ),
    "star.ts": (
        "export * from './b';\n",
        "import './b'; export * from './b';\n",
    ),
    "star_as_namespace.ts": (
        "export * as ns from './b';\n",
        "import './b'; export * as ns from './b';\n",
    ),
    "double_quotes.ts": (
        'export * from "./b";\n',
        'import "./b"; export * from "./b";\n',
    ),
    "javascript.js": (
        "export { default as A } from './b';\n",
        "import './b'; export { default as A } from './b';\n",
    ),
    "jsx.tsx": (
        "export { A } from './b';\nexport const App = () => <A />;\n",
        "import './b'; export { A } from './b';\nexport const App = () => <A />;\n",
    ),
    "package.ts": (
        "export { debounce } from 'lodash';\n",
        "import 'lodash'; export { debounce } from 'lodash';\n",
    ),
    "clause_over_several_lines.ts": (
        "export {\n  A,\n  C,\n} from './b';\n",
        "import './b'; export {\n  A,\n  C,\n} from './b';\n",
    ),
    "inside_declare_module.d.ts": (
        "declare module 'm' {\n  export * from './b';\n}\n",
        "declare module 'm' {\n  import './b'; export * from './b';\n}\n",
    ),
    "same_module_twice.ts": (
        "export { A } from './b';\nexport { C } from './b';\n",
        "import './b'; export { A } from './b';\nimport './b'; export { C } from './b';\n",
    ),
    "also_imported.ts": (
        "import { A } from './b';\nexport { C } from './b';\nnew A();\n",
        "import { A } from './b';\nimport './b'; export { C } from './b';\nnew A();\n",
    ),
    "required_before.js": (
        "const b = require('./b');\nexport { A } from './b';\n",
        "const b = require('./b');\nimport './b'; export { A } from './b';\n",
    ),
    "beside_other_code.ts": (
        "export { A } from './b';\nexport function f() {\n  return g();\n}\n",
        "import './b'; export { A } from './b';\nexport function f() {\n  return g();\n}\n",
    ),
    # Type-only: crg marks the import `type_only`, a dependency that does not run.
    "type_statement.ts": (
        "export type { C } from './b';\n",
        "import type {} from './b'; export type { C } from './b';\n",
    ),
    "type_names_only.ts": (
        "export { type A, type C } from './b';\n",
        "import { type A, type C } from './b'; export { type A, type C } from './b';\n",
    ),
    # No names at all still loads ./b, and crg's `import {} from './b'` is no type-only import.
    "no_names.ts": (
        "export {} from './b';\n",
        "import './b'; export {} from './b';\n",
    ),
    "type_and_value_names.ts": (
        "export { type C, A } from './b';\n",
        "import './b'; export { type C, A } from './b';\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_reexport_gives_the_same_graph_as_its_import_twin(tmp_path, monkeypatch, name):
    reexport, twin = TWIN_CASES[name]

    with_rule = graph_rows(tmp_path / "reexport", name, reexport)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected


def test_type_names_under_verbatim_module_syntax_give_a_value_import(tmp_path, monkeypatch):
    # tsc then emits `export {} from './b'`, which still loads ./b; crg's twin says so too.
    tsconfig = '{"compilerOptions": {"verbatimModuleSyntax": true}}\n'
    for directory in ("reexport", "twin"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "tsconfig.json").write_text(tsconfig)
    reexport = "export { type A, type C } from './b';\n"
    twin = "import { type A, type C } from './b'; export { type A, type C } from './b';\n"

    with_rule = graph_rows(tmp_path / "reexport", "a.ts", reexport)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", "a.ts", twin)

    assert with_rule == expected


# Shapes the rule must leave exactly as crg makes them: no module is named.
UNCHANGED_CASES = {
    "local_names.ts": "const A = 1;\nexport { A };\n",
    "declaration.ts": "export const x = 1;\nexport function f() {}\nexport class K {}\n",
    "default_function.ts": "export default function f() {}\n",
    "import_only.ts": "import { A } from './b';\nnew A();\n",
    # tree-sitter cannot parse `export type *`; with no sound tree there is no twin to give.
    "type_star_does_not_parse.ts": "export type * from './b';\n",
}

# Shapes that look like a re-export but are not one.
FALSE_POSITIVE_CASES = {
    # A string straight after `export`, as crg's own import reader would take it.
    "default_string.ts": "export default './b';\n",
    "in_a_comment.ts": "// export { A } from './b';\nconst x = 1;\n",
    "in_a_string.ts": "const s = \"export * from './b'\";\n",
    "variable_named_from.ts": "export const from = './b';\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_reexports_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


# A repository whose module is reached three ways: a relative path, a tsconfig path alias and a
# workspace package. crg resolves all three while parsing; the full build then runs its
# post-build passes over every stored edge.
REPOSITORY_FILES = {
    "package.json": '{"name": "root", "private": true, "workspaces": ["packages/*"]}\n',
    "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@app/*": ["src/*"]}}}\n',
    "src/b.ts": B_TS,
    "packages/lib/package.json": '{"name": "@acme/lib", "main": "src/index.ts"}\n',
    "packages/lib/src/index.ts": "export const lib = 1;\n",
}
MODULES = {"relative": "./b", "tsconfig_alias": "@app/b", "workspace_package": "@acme/lib"}


def built_edges(repo: Path, barrel: str) -> list[tuple]:
    """The edges a full build stores for ``src/barrel.ts``, without the fork's rule tag."""
    for name, text in REPOSITORY_FILES.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    (repo / "src/barrel.ts").write_text(barrel)
    (repo / ".git").mkdir()
    result = build_or_update_graph(full_rebuild=True, repo_root=str(repo), postprocess="full")
    assert result["status"] == "ok", result
    with GraphStore(repo / ".code-review-graph" / "graph.db") as store:
        edges = store.get_edges_by_source(str(repo / "src/barrel.ts"))
    root = f"{repo.as_posix()}/"
    return sorted(
        (
            e.kind, e.target_qualified.replace(root, ""), e.line,
            repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
    )


@pytest.mark.parametrize("module", sorted(MODULES))
def test_reexport_keeps_the_twins_edge_through_a_full_build(tmp_path, monkeypatch, module):
    # Parse in this process, so that switching the rule off reaches the parser.
    monkeypatch.setenv("CRG_SERIAL_PARSE", "1")
    specifier = MODULES[module]
    reexport = f"export * from '{specifier}';\n"
    twin = f"import '{specifier}'; export * from '{specifier}';\n"

    with_rule = built_edges(tmp_path / "reexport", reexport)
    without_this_rule(monkeypatch)
    expected = built_edges(tmp_path / "twin", twin)

    assert with_rule == expected
    # Two empty lists would also be equal: the build must have stored the import.
    assert any(kind == "IMPORTS_FROM" for kind, *_ in with_rule)


def test_edges_the_rule_adds_name_the_rule(tmp_path):
    _, edges = parse(tmp_path, "a.ts", "import { A } from './b';\nexport * from './b';\n")

    tagged = {(e.kind, e.line) for e in edges if e.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("IMPORTS_FROM", 2)}
