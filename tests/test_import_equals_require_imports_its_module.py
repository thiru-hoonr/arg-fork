"""``import x = require('./b')`` imports ``./b``: it gets the IMPORTS_FROM edge.

Origin: fork rule ``import-equals-imports`` (crg-fork, branch ``fork/rules``). tree-sitter puts the
module of TypeScript's ``import x = require('m')`` inside an ``import_require_clause``, and crg
reads a module only from a string straight under the import statement, so the import gets no edge.
The twin of every case is the same file written as ``import * as x from 'm'``, with the rule
switched off: both bind ``x`` to the whole module, and crg's edge for the twin is the edge the
``import =`` must get. (``const x = require('m')`` is not a twin: crg adds a CALLS to ``require``.)
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.import_equals import add_import_equals_imports
from code_review_graph.tools.build import build_or_update_graph

RULE_NAME = "import-equals-imports"

# The module every case imports.
B_TS = "export function g() {}\nexport class K {}\nexport type C = number;\n"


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
    others = tuple(rule for rule in javascript.RULES if rule is not add_import_equals_imports)
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the `import =`, then its twin written as `import * as`.
TWIN_CASES = {
    "relative.ts": (
        "import models = require('./b');\n",
        "import * as models from './b';\n",
    ),
    "double_quotes.ts": (
        'import models = require("./b");\n',
        'import * as models from "./b";\n',
    ),
    "package.ts": (
        "import React = require('react');\n",
        "import * as React from 'react';\n",
    ),
    "name_used.ts": (
        "import models = require('./b');\n"
        "export function f() {\n  return models.g();\n}\nnew models.K();\n",
        "import * as models from './b';\n"
        "export function f() {\n  return models.g();\n}\nnew models.K();\n",
    ),
    "jsx.tsx": (
        "import React = require('react');\nexport const App = () => <div />;\n",
        "import * as React from 'react';\nexport const App = () => <div />;\n",
    ),
    # ghost's `apps/admin/src/analytics/types/svg.d.ts` imports React this way.
    "inside_declare_module.d.ts": (
        "declare module 'm' {\n  import React = require('react');\n}\n",
        "declare module 'm' {\n  import * as React from 'react';\n}\n",
    ),
    # crg takes an import's line from the statement, not from where its module is written.
    "module_on_a_later_line.ts": (
        "import models =\n  require('./b');\n",
        "import * as models from\n  './b';\n",
    ),
    "name_on_a_later_line.ts": (
        "import\n  models = require('./b');\n",
        "import\n  * as models from './b';\n",
    ),
    "same_module_twice.ts": (
        "import a = require('./b');\nimport b = require('./b');\n",
        "import * as a from './b';\nimport * as b from './b';\n",
    ),
    "also_imported.ts": (
        "import { K } from './b';\nimport models = require('./b');\nnew K();\n",
        "import { K } from './b';\nimport * as models from './b';\nnew K();\n",
    ),
    "beside_other_code.ts": (
        "import models = require('./b');\nexport function f() {\n  return h();\n}\n",
        "import * as models from './b';\nexport function f() {\n  return h();\n}\n",
    ),
    # Type-only: crg marks the import `type_only`, a dependency that does not run.
    "type_only.ts": (
        "import type T = require('./b');\nlet c: T.C;\n",
        "import type * as T from './b';\nlet c: T.C;\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_import_equals_gives_the_same_graph_as_its_import_star_twin(tmp_path, monkeypatch, name):
    import_equals, twin = TWIN_CASES[name]

    with_rule = graph_rows(tmp_path / "import_equals", name, import_equals)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected


def test_type_only_stays_type_only_under_verbatim_module_syntax(tmp_path, monkeypatch):
    # tsc removes `import type` whatever the setting; crg's twin says so too.
    tsconfig = '{"compilerOptions": {"verbatimModuleSyntax": true}}\n'
    for directory in ("import_equals", "twin"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "tsconfig.json").write_text(tsconfig)

    with_rule = graph_rows(tmp_path / "import_equals", "a.ts", "import type T = require('./b');\n")
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", "a.ts", "import type * as T from './b';\n")

    assert with_rule == expected


# Shapes the rule must leave exactly as crg makes them: no `import = require` is parsed.
UNCHANGED_CASES = {
    "plain_require.ts": "const models = require('./b');\n",
    "import_star.ts": "import * as models from './b';\n",
    # tree-sitter cannot parse `export import`; with no sound tree there is no twin to give.
    "export_import_does_not_parse.ts": "export import models = require('./b');\n",
    # The JavaScript grammar has no `import =`: the line is an error there, as it is for tsc.
    "javascript.js": "import models = require('./b');\n",
}

# Shapes that look like an `import = require` but are not one.
FALSE_POSITIVE_CASES = {
    # A namespace alias names no module.
    "namespace_alias.ts": "namespace Foo { export const x = 1; }\nimport x = Foo.x;\n",
    "in_a_comment.ts": "// import models = require('./b');\nconst x = 1;\n",
    "in_a_string.ts": "const s = \"import models = require('./b')\";\n",
    "assignment_from_require.ts": "let models;\nmodels = require('./b');\n",
    # Not a module name (tsc: "String literal expected"), though the tree's source is './b'.
    "module_not_a_string_literal.ts": "const x = '';\nimport models = require('./b' + x);\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_import_equals_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


def test_a_javascript_file_logs_no_rule_failure(tmp_path, caplog):
    # The JavaScript grammar has no `import_require_clause`, so a query for it cannot compile.
    with caplog.at_level(logging.WARNING, logger="code_review_graph.rules"):
        parse(tmp_path, "a.js", "const models = require('./b');\n")

    messages = [record.getMessage() for record in caplog.records]
    failures = [message for message in messages if "add_import_equals_imports" in message]
    assert failures == []


# A repository whose module is reached three ways: a relative path, a tsconfig path alias and a
# workspace package. crg resolves all three while parsing; the full build then runs its
# post-build passes over every stored edge, including the calls made through the imported name.
REPOSITORY_FILES = {
    "package.json": '{"name": "root", "private": true, "workspaces": ["packages/*"]}\n',
    "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@app/*": ["src/*"]}}}\n',
    "src/b.ts": B_TS,
    "packages/lib/package.json": '{"name": "@acme/lib", "main": "src/index.ts"}\n',
    "packages/lib/src/index.ts": "export function g() {}\nexport class K {}\n",
}
MODULES = {"relative": "./b", "tsconfig_alias": "@app/b", "workspace_package": "@acme/lib"}
USES = "export function f() {\n  return m.g();\n}\nnew m.K();\n"


def built_edges(repo: Path, importer: str) -> list[tuple]:
    """The edges a full build stores from ``src/a.ts`` and its Function, without the rule tag."""
    for name, text in REPOSITORY_FILES.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    (repo / "src/a.ts").write_text(importer)
    (repo / ".git").mkdir()
    result = build_or_update_graph(full_rebuild=True, repo_root=str(repo), postprocess="full")
    assert result["status"] == "ok", result
    a_ts = str(repo / "src/a.ts")
    with GraphStore(repo / ".code-review-graph" / "graph.db") as store:
        edges = store.get_edges_by_source(a_ts) + store.get_edges_by_source(f"{a_ts}::f")
    root = f"{repo.as_posix()}/"
    return sorted(
        (
            e.kind, e.source_qualified.replace(root, ""), e.target_qualified.replace(root, ""),
            e.line, repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
    )


@pytest.mark.parametrize("module", sorted(MODULES))
def test_import_equals_keeps_the_twins_edges_through_a_full_build(tmp_path, monkeypatch, module):
    # Parse in this process, so that switching the rule off reaches the parser.
    monkeypatch.setenv("CRG_SERIAL_PARSE", "1")
    specifier = MODULES[module]
    import_equals = f"import m = require('{specifier}');\n{USES}"
    twin = f"import * as m from '{specifier}';\n{USES}"

    with_rule = built_edges(tmp_path / "import_equals", import_equals)
    without_this_rule(monkeypatch)
    expected = built_edges(tmp_path / "twin", twin)

    assert with_rule == expected
    # Two empty lists would also be equal: the build must have stored the import.
    assert any(kind == "IMPORTS_FROM" for kind, *_ in with_rule)


def test_edges_the_rule_adds_name_the_rule(tmp_path):
    _, edges = parse(tmp_path, "a.ts", "import { K } from './b';\nimport m = require('./b');\n")

    tagged = {(e.kind, e.line) for e in edges if e.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("IMPORTS_FROM", 2)}
