"""Resolve an import through a path alias that a referenced tsconfig declares.

A solution-style ``tsconfig.json`` holds no files of its own, only ``references`` to the projects
that do; the compiler gives each file the options of the referenced project whose ``include``
covers it. crg reads only the nearest config, which has no ``paths``, so the import keeps the raw
specifier and every call to a name it imports stays unbound (SYN-F-606)::

    // admin/tsconfig.json:      {"files": [], "references": [{"path": "./tsconfig.app.json"}]}
    // admin/tsconfig.app.json:  {"compilerOptions": {"paths": {"@/*": ["./src/*"]}},
    //                            "include": ["src"]}
    import { reloadAdmin } from '@/auth/reload';  // crg: IMPORTS_FROM '@/auth/reload'
    reloadAdmin();                                //      CALLS reloadAdmin
    import { reloadAdmin } from './auth/reload';  // the twin: IMPORTS_FROM src/auth/reload.ts
    reloadAdmin();                                //      CALLS src/auth/reload.ts::reloadAdmin

This rule finds the referenced project that includes the file, maps each specifier crg left
unresolved through that project's ``paths`` with crg's own alias matcher, and reads the twin: the
file with each such specifier written as the relative path to the file it maps to. Every edge
gets the target crg gives it in the twin.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import tsconfig_resolver
from ._edges import file_path, retarget_imports

if TYPE_CHECKING:
    from ...parser import CodeParser, EdgeInfo, NodeInfo
    from ...tsconfig_resolver import TsconfigResolver

RULE_NAME = "referenced-tsconfig-aliases"

# The compiler's default `include` when a config lists neither `files` nor `include`.
_EVERY_FILE = ("**/*",)

_GLOB_CHARACTERS = re.compile(r"[*?]")


def resolve_referenced_tsconfig_aliases(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each edge the target crg gives it when the file's aliased imports are relative."""
    # crg writes a resolved module as an absolute path, an unresolved one as written.
    unresolved = {
        edge.target
        for edge in edges
        if edge.kind == "IMPORTS_FROM" and not Path(edge.target).is_absolute()
    }
    if not unresolved:
        return nodes, edges
    path = file_path(nodes)
    resolver = parser._tsconfig_resolver
    project = _owning_project(resolver, path)
    if project is None:
        return nodes, edges
    retargets = _retargets(resolver, project, unresolved, path)
    if not retargets:
        return nodes, edges
    return nodes, retarget_imports(
        parser,
        language,
        source,
        nodes,
        edges,
        retargets,
        resolve_referenced_tsconfig_aliases,
        RULE_NAME,
    )


def _owning_project(resolver: TsconfigResolver, path: Path) -> dict[str, Any] | None:
    """The options, as crg's resolver parses them, of the referenced project that includes *path*,
    when its nearest config is a solution."""
    nearest = _nearest_config(path)
    if nearest is None:
        return None
    solution = _read(resolver, nearest)
    # `"files": []` with no `include` is a config with no files: only its references have any.
    if solution.get("files") != [] or "include" in solution:
        return None
    for reference in solution.get("references") or []:
        config_path = nearest.parent / str(reference.get("path", ""))
        if config_path.is_file() and _includes(_read(resolver, config_path), config_path, path):
            return resolver._parse_tsconfig(config_path)
    return None


def _nearest_config(path: Path) -> Path | None:
    """The config crg's resolver picks for *path*: the first config name found walking up."""
    for directory in path.resolve().parents:
        for name in tsconfig_resolver._TSCONFIG_NAMES:
            if (directory / name).is_file():
                return directory / name
    return None


def _read(resolver: TsconfigResolver, config_path: Path) -> dict[str, Any]:
    """The config file's own keys (no `extends`), read as JSONC the way crg reads configs."""
    try:
        text = config_path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(resolver._strip_jsonc_comments(text))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _includes(config: dict[str, Any], config_path: Path, path: Path) -> bool:
    """Whether *path* is one of *config*'s files: listed, or included and not excluded."""
    relative = Path(os.path.relpath(path.resolve(), config_path.parent.resolve())).as_posix()
    if relative in (config.get("files") or []):
        return True
    include = config.get("include") or ([] if "files" in config else _EVERY_FILE)
    excluded = _matches_any(config.get("exclude") or [], relative)
    return _matches_any(include, relative) and not excluded


def _matches_any(patterns: Sequence[str], relative: str) -> bool:
    """Whether *relative* matches one of tsconfig's `include`/`exclude` *patterns*."""
    for pattern in patterns:
        pattern = pattern.removeprefix("./").rstrip("/")
        if _GLOB_CHARACTERS.search(pattern):
            if re.fullmatch(_glob_regex(pattern), relative):
                return True
        # A pattern with no wildcard names a file, or a directory and everything under it.
        elif relative == pattern or relative.startswith(pattern + "/"):
            return True
    return False


def _glob_regex(pattern: str) -> str:
    """tsconfig's glob as a regex: `**/` is any directories, `*` and `?` stay in one name."""
    parts = re.split(r"(\*\*/|\*|\?)", pattern)
    wildcard = {"**/": "(?:.*/)?", "*": "[^/]*", "?": "[^/]"}
    return "".join(wildcard.get(part, re.escape(part)) for part in parts)


def _retargets(
    resolver: TsconfigResolver, project: dict[str, Any], specifiers: set[str], path: Path
) -> dict[str, str]:
    """For each specifier the project's `paths` map to a file, the relative specifier for it."""
    paths = project.get("paths")
    if not paths:
        return {}
    # Like crg's resolver: `paths` resolve against `baseUrl` when set, else the declaring config.
    anchor = Path(project.get("_base_url_dir") or project["_paths_dir"])
    found = {}
    for specifier in specifiers:
        target = resolver._match_and_probe(specifier, paths, anchor)
        if target is not None:
            found[specifier] = _relative_specifier(Path(target), path)
    return found


def _relative_specifier(target: Path, path: Path) -> str:
    """The specifier that names *target* from *path*'s directory, as written in an import."""
    # `./` keeps it relative to the file: `./../x` is `../x`, and a bare `x` would be a package.
    return "./" + Path(os.path.relpath(target, path.resolve().parent)).as_posix()
