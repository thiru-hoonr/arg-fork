"""The impact radius walks code; comments and docstrings are neither changed nor impacted.

Comment and Docstring nodes describe code, but the impact radius treated them as code: every
node of a changed file was a starting point, so a well-commented file filled ``changed_nodes``
(capped at 100) with comments and cut its functions, and the file -> comment CONTAINS edges
filled ``edges`` (capped at 150). The walk also followed DOCUMENTS edges backwards, so an
impacted function's docstring was reported as impacted too.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.tools import query

PYTHON = {
    "helpers.py": '''\
"""Helpers."""


# The one helper.
def helper(value):
    """Return the value."""
    return value  # unchanged
''',
    "callers.py": '''\
from helpers import helper


# Calls the helper.
def caller():
    """Call the helper."""
    return helper(1)  # one
''',
}
JAVASCRIPT = {
    "helpers.js": """\
/** The one helper. */
export function helper(value) {
  return value;  // unchanged
}
""",
    "callers.js": """\
import { helper } from "./helpers.js";

/** Calls the helper. */
export function caller() {
  return helper(1);  // one
}
""",
}


def _impact_of_helpers(tmp_path: Path, files: dict[str, str]) -> dict:
    """Build a graph of ``files`` and return the impact radius of the helpers file."""
    (tmp_path / ".code-review-graph").mkdir()
    for name, source in files.items():
        (tmp_path / name).write_text(source, encoding="utf-8")
    os.environ["CRG_SERIAL_PARSE"] = "1"
    with GraphStore(tmp_path / ".code-review-graph" / "graph.db") as store:
        full_build(tmp_path, store)
    helpers = next(name for name in files if name.startswith("helpers"))
    return query.get_impact_radius(repo_root=str(tmp_path), changed_files=[helpers])


LANGUAGES = pytest.mark.parametrize("files", [PYTHON, JAVASCRIPT], ids=["python", "javascript"])
# the SQL traversal is the default; CRG_BFS_ENGINE=networkx selects the other one
ENGINES = pytest.mark.parametrize("engine", ["sql", "networkx"], indirect=True)


@pytest.fixture
def engine(request, monkeypatch):
    """Select the impact traversal under test."""
    monkeypatch.setattr("code_review_graph.graph.BFS_ENGINE", request.param)
    return request.param


@LANGUAGES
@ENGINES
def test_a_changed_files_comments_are_not_changed_code(tmp_path, files, engine):
    result = _impact_of_helpers(tmp_path, files)

    assert [n["kind"] for n in result["changed_nodes"]] == ["File", "Function"]
    code = {n["qualified_name"] for n in result["changed_nodes"] + result["impacted_nodes"]}
    contained = {e["target"] for e in result["edges"] if e["kind"] == "CONTAINS"}
    assert contained <= code, "a CONTAINS edge leads to a comment"
    assert "DOCUMENTS" not in {e["kind"] for e in result["edges"]}


@LANGUAGES
@ENGINES
def test_an_impacted_functions_comments_are_not_impacted(tmp_path, files, engine):
    result = _impact_of_helpers(tmp_path, files)

    # the caller's file and the caller, ranked by score; not the caller's comment or docstring
    assert [(n["kind"], n["name"]) for n in result["impacted_nodes"] if n["kind"] != "File"] \
        == [("Function", "caller")]
