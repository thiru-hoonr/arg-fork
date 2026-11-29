"""``import { x } from '@/auth/reload'`` resolves when ``@/*`` is declared in a referenced tsconfig.

Origin: fork rule ``referenced-tsconfig-aliases`` (crg-fork, findings SYN-F-606 and SYN-F-666).
A solution-style ``tsconfig.json`` (``"files": []`` and ``references``) holds no files and no
``paths``; the compiler gives a file the options of the referenced project whose ``include``
covers it. crg reads only the nearest config, so every import through that project's aliases
keeps the raw specifier, and every call to a name it imports stays unbound. The twin of every
case is the same file with each such specifier written as the relative path it maps to, with the
rule switched off: crg's graph for the twin is the graph the original must get.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import referenced_tsconfig_aliases
from code_review_graph.rules.javascript.referenced_tsconfig_aliases import (
    resolve_referenced_tsconfig_aliases,
)
from code_review_graph.tsconfig_resolver import TsconfigResolver

RULE_NAME = "referenced-tsconfig-aliases"

# A solution config in admin/, as in ghost's apps/admin: the app, the build tool and the scripts
# are separate projects, each with its own `@/*`. The first reference names no file.
REPO_FILES = {
    "admin/tsconfig.json": (
        '{\n  "files": [],\n  // the projects\n  "references": [\n'
        '    { "path": "./tsconfig.gone.json" },\n'
        '    { "path": "./tsconfig.app.json" },\n    { "path": "./tsconfig.node.json" },\n'
        '    { "path": "./tsconfig.scripts.json" },\n  ],\n}\n'
    ),
    "admin/tsconfig.app.json": (
        '{"compilerOptions": {"paths": {"@/*": ["./src/*"], "@test-utils/*": ["./test-utils/*"]}},'
        ' "include": ["./src", "test-utils/"],'
        ' "exclude": ["src/*/*.sk?p.ts", "test-utils/**/*.gen.ts"]}\n'
    ),
    # `files` instead of `include`; `paths` resolve against `baseUrl`, not against this config.
    "admin/tsconfig.node.json": (
        '{"compilerOptions": {"baseUrl": "./node-src", "paths": {"@/*": ["./*"]}},'
        ' "files": ["vite.config.ts"]}\n'
    ),
    # Neither `files` nor `include`: every file under admin/, less what `exclude` names.
    "admin/tsconfig.scripts.json": (
        '{"compilerOptions": {"paths": {"@/*": ["./scripts-src/*"]}},'
        ' "exclude": ["src", "test-utils", "orphans"]}\n'
    ),
    "admin/scripts-src/task.ts": "export function task() {}\n",
    "admin/src/auth/limits.ts": "export const LIMITS = [1, 2];\n",
    "admin/src/auth/reload.ts": "export function reloadAdmin() {}\nexport interface Card {}\n",
    "admin/test-utils/acceptance/index.ts": (
        "export { renderAdminApp } from './render-admin-app';\n"
    ),
    "admin/test-utils/acceptance/render-admin-app.tsx": "export function renderAdminApp() {}\n",
    "admin/node-src/plugin.ts": "export function plugin() {}\n",
    # An ordinary config: crg already resolves its alias.
    "plain/tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}\n',
    "plain/src/util.ts": "export function util() {}\n",
    # A config with files of its own is the file's project, whatever it references.
    "own/tsconfig.json": (
        '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}},'
        ' "references": [{"path": "./tsconfig.other.json"}]}\n'
    ),
    "own/tsconfig.other.json": '{"compilerOptions": {"paths": {"@/*": ["./other/*"]}}}\n',
    "own/other/util.ts": "export function util() {}\n",
    # `"files": []` with an `include` still has files of its own.
    "mixed/tsconfig.json": (
        '{"files": [], "include": ["src"], "references": [{"path": "./tsconfig.other.json"}]}\n'
    ),
    "mixed/tsconfig.other.json": '{"compilerOptions": {"paths": {"@/*": ["./other/*"]}}}\n',
    "mixed/other/util.ts": "export function util() {}\n",
    # A solution whose project declares no `paths`.
    "bare/tsconfig.json": '{"files": [], "references": [{"path": "./tsconfig.app.json"}]}\n',
    "bare/tsconfig.app.json": '{"include": ["src"]}\n',
}


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    for relative, text in REPO_FILES.items():
        (directory / relative).parent.mkdir(parents=True, exist_ok=True)
        (directory / relative).write_text(text)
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


def rule_failures(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings the rule runner logged for a rule that raised."""
    return [record.getMessage() for record in caplog.records if "fork rule" in record.getMessage()]


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(
        rule for rule in javascript.RULES if rule is not resolve_referenced_tsconfig_aliases
    )
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the file, its source, then its twin with the alias written as a relative path.
TWIN_CASES = {
    "call_through_alias": (
        "admin/src/page.ts",
        "import { reloadAdmin } from '@/auth/reload';\nreloadAdmin();\n",
        "import { reloadAdmin } from './auth/reload';\nreloadAdmin();\n",
    ),
    # crg follows the barrel's re-export once the import resolves.
    "barrel_directory": (
        "admin/src/route.test.tsx",
        "import { renderAdminApp } from '@test-utils/acceptance';\nrenderAdminApp();\n",
        "import { renderAdminApp } from '../test-utils/acceptance';\nrenderAdminApp();\n",
    ),
    # A test's call has a reverse TESTED_BY edge whose source is the called function.
    "test_calls_an_imported_function": (
        "admin/src/page.test.ts",
        "import { reloadAdmin } from '@/auth/reload';\n"
        "it('reloads', () => {\n  reloadAdmin();\n});\n",
        "import { reloadAdmin } from './auth/reload';\n"
        "it('reloads', () => {\n  reloadAdmin();\n});\n",
    ),
    # A fork rule gives `open` its own Function and moves the call to it from crg's source.
    "call_in_a_function_a_fork_rule_adds": (
        "admin/src/menu.ts",
        "import { reloadAdmin } from '@/auth/reload';\n"
        "export function menu() {\n  return { open: () => reloadAdmin() };\n}\n",
        "import { reloadAdmin } from './auth/reload';\n"
        "export function menu() {\n  return { open: () => reloadAdmin() };\n}\n",
    ),
    # The fork's each-table rule moves the test's edges to the line of the whole call.
    "call_in_an_each_test": (
        "admin/src/each.test.ts",
        "import { reloadAdmin } from '@/auth/reload';\n"
        "it.each([\n  [1],\n])('reloads %i', () => {\n  reloadAdmin();\n});\n",
        "import { reloadAdmin } from './auth/reload';\n"
        "it.each([\n  [1],\n])('reloads %i', () => {\n  reloadAdmin();\n});\n",
    ),
    # Once the import resolves, crg also records how it resolved the receiver.
    "method_of_an_imported_value": (
        "admin/src/limits.ts",
        "import { LIMITS } from '@/auth/limits';\nexport const has = LIMITS.includes(1);\n",
        "import { LIMITS } from './auth/limits';\nexport const has = LIMITS.includes(1);\n",
    ),
    # The repeated-loads rule, just before this one, gives the second load its own edge.
    "module_loaded_twice": (
        "admin/src/twice.ts",
        "import type { Card } from '@/auth/reload';\nconst r = require('@/auth/reload');\n",
        "import type { Card } from './auth/reload';\nconst r = require('./auth/reload');\n",
    ),
    "type_import": (
        "admin/src/card.ts",
        "import type { Card } from '@/auth/reload';\nexport const c: Card = {};\n",
        "import type { Card } from './auth/reload';\nexport const c: Card = {};\n",
    ),
    "second_included_folder": (
        "admin/test-utils/session.ts",
        "import { reloadAdmin } from '@/auth/reload';\nexport const r = reloadAdmin;\n",
        "import { reloadAdmin } from '../src/auth/reload';\nexport const r = reloadAdmin;\n",
    ),
    # The build tool's file belongs to tsconfig.node.json, whose `@/*` is node-src/.
    "other_referenced_project": (
        "admin/vite.config.ts",
        "import { plugin } from '@/plugin';\nplugin();\n",
        "import { plugin } from './node-src/plugin';\nplugin();\n",
    ),
    # The fork's re-export rule gives `export … from` its edge; this rule resolves that one too.
    "re_export": (
        "admin/src/index.ts",
        "export { reloadAdmin } from '@/auth/reload';\n",
        "export { reloadAdmin } from './auth/reload';\n",
    ),
    "project_with_no_include": (
        "admin/scripts/run.ts",
        "import { task } from '@/task';\ntask();\n",
        "import { task } from '../scripts-src/task';\ntask();\n",
    ),
    # `*` in `src/*/*.skip.ts` stays in one directory, so a deeper file is still the app's.
    "deeper_than_the_exclude": (
        "admin/src/legacy/deep/new.skip.ts",
        "import { reloadAdmin } from '@/auth/reload';\n",
        "import { reloadAdmin } from '../../auth/reload';\n",
    ),
    # `src` includes src/ and what is under it, not src-old/: that file is the scripts'.
    "folder_named_like_an_include": (
        "admin/src-old/run.ts",
        "import { task } from '@/task';\ntask();\n",
        "import { task } from '../scripts-src/task';\ntask();\n",
    ),
    # One alias maps to a file and one does not: only the first changes.
    "with_a_missing_alias": (
        "admin/src/some.ts",
        "import { reloadAdmin } from '@/auth/reload';\nimport { x } from '@/missing';\n",
        "import { reloadAdmin } from './auth/reload';\nimport { x } from '@/missing';\n",
    ),
    "dynamic_import": (
        "admin/src/lazy.ts",
        "export async function f() {\n  return import('@/auth/reload');\n}\n",
        "export async function f() {\n  return import('./auth/reload');\n}\n",
    ),
    "two_aliases": (
        "admin/src/both.test.tsx",
        "import { reloadAdmin } from '@/auth/reload';\n"
        "import { renderAdminApp } from '@test-utils/acceptance';\n"
        "reloadAdmin();\nrenderAdminApp();\n",
        "import { reloadAdmin } from './auth/reload';\n"
        "import { renderAdminApp } from '../test-utils/acceptance';\n"
        "reloadAdmin();\nrenderAdminApp();\n",
    ),
    # The same text in a plain string is not an import; crg makes no edge for it either way.
    "alias_text_in_a_string": (
        "admin/src/text.ts",
        "import { reloadAdmin } from '@/auth/reload';\nexport const s = '@/auth/reload';\n",
        "import { reloadAdmin } from './auth/reload';\nexport const s = '@/auth/reload';\n",
    ),
}


@pytest.mark.parametrize("case", sorted(TWIN_CASES))
def test_alias_from_a_referenced_tsconfig_gives_the_twins_graph(
    tmp_path, monkeypatch, caplog, case
):
    name, original, twin = TWIN_CASES[case]

    with_rule = graph_rows(tmp_path / "original", name, original)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected
    assert rule_failures(caplog) == []


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    # crg already resolves an alias from the nearest config.
    "ordinary_config": ("plain/src/page.ts", "import { util } from '@/util';\nutil();\n"),
    # No referenced project includes the file, so the compiler gives it no `paths` either.
    "file_in_no_project": (
        "admin/orphans/run.ts", "import { reloadAdmin } from '@/auth/reload';\n"
    ),
    "config_with_its_own_files": ("own/src/page.ts", "import { util } from '@/util';\nutil();\n"),
    "solution_with_an_include": (
        "mixed/src/page.ts", "import { util } from '@/util';\nutil();\n"
    ),
    "excluded_file": (
        "admin/src/legacy/old.skip.ts", "import { reloadAdmin } from '@/auth/reload';\n"
    ),
    "excluded_at_any_depth": (
        "admin/test-utils/a/b/data.gen.ts", "import { reloadAdmin } from '@/auth/reload';\n"
    ),
    "alias_to_a_missing_file": ("admin/src/gone.ts", "import { x } from '@/missing';\n"),
    "project_with_no_paths": ("bare/src/page.ts", "import { x } from '@/x';\n"),
    "file_with_no_config": ("loose/page.ts", "import { x } from '@/x';\n"),
    "package": ("admin/src/react.ts", "import React from 'react';\n"),
    "no_imports": ("admin/src/none.ts", "export const x = 1;\n"),
    # Around a parse error the twin can parse to something else; the file is left as crg read it.
    "parse_error": (
        "admin/src/broken.ts", "import { reloadAdmin } from '@/auth/reload';\nconst x = (;\n"
    ),
}

# Shapes that look like an aliased import but are not.
FALSE_POSITIVE_CASES = {
    "in_a_comment": ("admin/src/c.ts", "// import { reloadAdmin } from '@/auth/reload';\n"),
    "in_a_string": ("admin/src/s.ts", "export const s = \"import { r } from '@/auth/reload'\";\n"),
}


@pytest.mark.parametrize("case", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_imports_crg_resolves_or_the_compiler_cannot_are_unchanged(
    tmp_path, monkeypatch, caplog, case
):
    name, source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[case]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_a_file_with_every_import_resolved_reads_no_referenced_config(tmp_path, monkeypatch):
    read = []
    parse_config = TsconfigResolver._parse_tsconfig

    def recording(self, path):
        read.append(Path(path).name)
        return parse_config(self, path)

    monkeypatch.setattr(TsconfigResolver, "_parse_tsconfig", recording)

    # `run` is unbound, so its CALLS target is a plain name: not an import to resolve.
    parse(tmp_path, "admin/src/rel.ts", "import { reloadAdmin } from './auth/reload';\nrun();\n")

    assert [name for name in read if name != "tsconfig.json"] == []


def test_no_twin_is_read_when_no_alias_maps_to_a_file(tmp_path, monkeypatch):
    twins = []
    monkeypatch.setattr(
        referenced_tsconfig_aliases, "retarget_imports", lambda *args: twins.append(args)
    )

    parse(tmp_path, "admin/src/gone.ts", "import { x } from '@/missing';\n")

    assert twins == []


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = (
        "import { reloadAdmin } from '@/auth/reload';\nimport React from 'react';\nreloadAdmin();\n"
    )

    _, edges = parse(tmp_path, "admin/src/page.ts", source)

    tagged = {
        (e.kind, e.line, e.target.replace(f"{tmp_path.as_posix()}/", ""))
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged == {
        ("IMPORTS_FROM", 1, "admin/src/auth/reload.ts"),
        ("CALLS", 3, "admin/src/auth/reload.ts::reloadAdmin"),
    }


def test_only_the_edges_the_twin_changes_name_the_rule_when_the_twin_reorders_them(tmp_path):
    # In the twin both loads name one file: crg keeps one edge and the repeated-loads rule adds
    # the other back at the end, so the twin's edges come in another order than the file's.
    source = (
        "const a = require('@/auth/reload');\n"
        "const b = require('./auth/reload');\n"
        "export function f() {}\n"
    )

    _, edges = parse(tmp_path, "admin/src/both_ways.ts", source)

    tagged = {
        (e.kind, e.line, e.target.replace(f"{tmp_path.as_posix()}/", ""))
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    second_load = next(e for e in edges if e.kind == "IMPORTS_FROM" and e.line == 2)
    assert tagged == {("IMPORTS_FROM", 1, "admin/src/auth/reload.ts")}
    # crg made the second load's edge in the file; it keeps no rule's tag.
    assert "fork_rule" not in second_load.extra
