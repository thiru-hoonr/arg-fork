"""``import type { Card } from './types.js'`` with only ``types.d.ts`` on disk imports that file.

Origin: fork rule ``declaration-file-imports`` (crg-fork, finding SYN-F-598). crg resolves a
JavaScript or TypeScript module by trying ``.ts``, ``.tsx``, ``.js`` and the other source
extensions, never ``.d.ts``, so a module that exists only as a declaration file keeps the raw
specifier as its target. The twin of every case is the same file with the specifier naming the
declaration file exactly (``'./types.d.ts'``), with the rule switched off: crg resolves a
specifier that names an existing file, and its graph for the twin is the graph the original must
get.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.declaration_imports import (
    resolve_declaration_file_imports,
)

RULE_NAME = "declaration-file-imports"

# The files beside every case: declaration files only, except where a name says otherwise.
REPO_FILES = {
    "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}\n',
    "src/types.d.ts": "export interface Card {}\nexport type Tone = 'a' | 'b';\n",
    "src/esm.d.mts": "export declare const e: number;\n",
    "src/cjs.d.cts": "export declare const c: number;\n",
    "src/pkg/index.d.ts": "export declare const p: number;\n",
    "src/gen/doc.d.ts": "export declare const doc: string;\n",
    # A declaration at the base URL, named like a function a case calls.
    "helpers.d.ts": "export declare function helpers(): void;\n",
    "src/sizes.json.d.ts": "declare const sizes: number[];\nexport default sizes;\n",
    # A source file and its declaration side by side: crg's resolver already picks the source.
    "src/both.js": "export const b = 1;\n",
    "src/both.d.ts": "export declare const b: number;\n",
}


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    for relative, text in REPO_FILES.items():
        (directory / relative).parent.mkdir(parents=True, exist_ok=True)
        (directory / relative).write_text(text)
    path = directory / "src" / name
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
        rule for rule in javascript.RULES if rule is not resolve_declaration_file_imports
    )
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the import, then its twin naming the declaration file.
TWIN_CASES = {
    "js_suffix.ts": (
        "import type { Card } from './types.js';\n",
        "import type { Card } from './types.d.ts';\n",
    ),
    "no_suffix.ts": (
        "import type { Card } from './types';\n",
        "import type { Card } from './types.d.ts';\n",
    ),
    "mjs_suffix.ts": (
        "import { e } from './esm.mjs';\n",
        "import { e } from './esm.d.mts';\n",
    ),
    "cjs_suffix.ts": (
        "import { c } from './cjs.cjs';\n",
        "import { c } from './cjs.d.cts';\n",
    ),
    "directory_index.ts": (
        "import { p } from './pkg';\n",
        "import { p } from './pkg/index.d.ts';\n",
    ),
    "path_alias.tsx": (
        "import { doc } from '@/gen/doc';\n",
        "import { doc } from '@/gen/doc.d.ts';\n",
    ),
    "json_module.tsx": (
        "import sizes from '@/sizes.json';\n",
        "import sizes from '@/sizes.json.d.ts';\n",
    ),
    "value_import.ts": (
        "import { Card } from './types.js';\nexport const c: Card = {};\n",
        "import { Card } from './types.d.ts';\nexport const c: Card = {};\n",
    ),
    # The fork's re-export rule gives `export … from` its edge; this rule resolves that one too.
    "re_export.ts": (
        "export type { Card } from './types.js';\n",
        "export type { Card } from './types.d.ts';\n",
    ),
    "require.ts": (
        "const t = require('./types.js');\n",
        "const t = require('./types.d.ts');\n",
    ),
    "dynamic_import.ts": (
        "export async function f() {\n  return import('./types.js');\n}\n",
        "export async function f() {\n  return import('./types.d.ts');\n}\n",
    ),
    "javascript.js": (
        "const t = require('./types.js');\n",
        "const t = require('./types.d.ts');\n",
    ),
    # A test's call has a reverse TESTED_BY edge whose source is the called function.
    "test_call.test.ts": (
        "import { helpers } from '../helpers';\nit('x', () => {\n  helpers();\n});\n",
        "import { helpers } from '../helpers.d.ts';\nit('x', () => {\n  helpers();\n});\n",
    ),
    "two_imports.ts": (
        "import type { Card } from './types.js';\nimport { doc } from '@/gen/doc';\n",
        "import type { Card } from './types.d.ts';\nimport { doc } from '@/gen/doc.d.ts';\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_import_of_a_declaration_file_gives_the_twins_graph(tmp_path, monkeypatch, name):
    original, twin = TWIN_CASES[name]

    with_rule = graph_rows(tmp_path / "original", name, original)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    # A source file beside its declaration: crg already points at the source.
    "source_beside_declaration.ts": "import { b } from './both.js';\n",
    "missing_module.ts": "import { x } from './missing.js';\n",
    "package.ts": "import React from 'react';\n",
    "no_imports.ts": "export const x = 1;\n",
    # Around a parse error the twin can parse to something else; the file is left as crg read it.
    "parse_error.ts": "import type { Card } from './types.js';\nconst x = (;\n",
}

# Shapes that look like an import of a declaration file but are not.
FALSE_POSITIVE_CASES = {
    "in_a_comment.ts": "// import type { Card } from './types.js';\nexport const x = 1;\n",
    "in_a_string.ts": "export const s = \"import type { Card } from './types.js'\";\n",
    # `require` with a non-literal argument gives crg no edge at all, so nothing to resolve.
    "computed_require.ts": "const name = './types.js';\nconst t = require(name);\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_imports_crg_resolves_or_cannot_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


# Targets that name no unresolved module: the rule must not look a declaration file up for them.
NO_LOOKUP_CASES = {
    "resolved_import.ts": "import { b } from './both.js';\n",
    "call.ts": "export function f() {\n  helpers();\n}\n",
}


@pytest.mark.parametrize("name", sorted(NO_LOOKUP_CASES))
def test_only_unresolved_imports_are_looked_up(tmp_path, monkeypatch, name):
    looked_up = []
    resolve = CodeParser._resolve_module_to_file

    def recording(self, module, *args, **kwargs):
        looked_up.append(module)
        return resolve(self, module, *args, **kwargs)

    monkeypatch.setattr(CodeParser, "_resolve_module_to_file", recording)

    parse(tmp_path, name, NO_LOOKUP_CASES[name])

    assert [module for module in looked_up if ".d." in module] == []


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = "import { b } from './both.js';\nimport type { Card } from './types.js';\n"

    _, edges = parse(tmp_path, "a.ts", source)

    tagged = {
        (e.kind, e.line, e.target.replace(f"{tmp_path.as_posix()}/", ""))
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged == {("IMPORTS_FROM", 2, "src/types.d.ts")}
