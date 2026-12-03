"""graph.json carries what the misc-node notebook writes into extra, and nothing else new.

The notebook (codemap-tasks/misc-share) adds a ``Misc`` node per covered file, whose ``extra``
holds its ``segments`` and ``coverage_percent``, and flags a File below the threshold with
``extra["coverage"]``. crg's export drops ``extra``, so these tests pin that the export keeps
exactly those keys, on exactly those kinds, in both the full and the seeded export.
"""

from __future__ import annotations

import json

import pytest

from code_review_graph.exports import export_json
from code_review_graph.graph import GraphStore
from code_review_graph.parser import EdgeInfo, NodeInfo
from code_review_graph.visualization import export_graph_data

SEGMENTS = [
    {"category": "import", "line_start": 1, "line_end": 3},
    {"category": "export", "line_start": 40, "line_end": 42},
]
FLAG = {"flag": "below 90%", "percent": 42.5, "source": "misc-node"}
# The columns crg's export gives every node; these tests check that nothing else is added.
CRG_NODE_KEYS = {
    "id", "kind", "name", "qualified_name", "file_path", "line_start", "line_end", "language",
    "parent_name", "is_test", "params", "return_type", "community_id",
}


def _node(kind: str, name: str, file_path: str, extra: dict) -> NodeInfo:
    """Return a JavaScript node in file_path with the given extra."""
    return NodeInfo(kind=kind, name=name, file_path=file_path, line_start=1, line_end=42,
                    language="javascript", extra=extra)


def _contains(file_path: str, name: str) -> EdgeInfo:
    """Return the CONTAINS edge from a file to the node named name in it."""
    return EdgeInfo(kind="CONTAINS", source=file_path, target=f"{file_path}::{name}",
                    file_path=file_path, line=1, extra={})


@pytest.fixture
def store(tmp_path):
    """A graph as the notebook leaves it: a Misc node, a flagged file, and lookalike kinds."""
    graph = GraphStore(tmp_path / "graph.db")
    nodes = [
        _node("File", "src/covered.js", "src/covered.js", {}),
        _node("Misc", "misc", "src/covered.js",
              {"source": "misc-node", "coverage_percent": 94.2, "segments": SEGMENTS}),
        _node("Function", "load", "src/covered.js",
              {"segments": SEGMENTS, "coverage": FLAG, "coverage_percent": 1.0}),
        _node("File", "src/flagged.js", "src/flagged.js", {"coverage": FLAG, "crg": 1}),
        _node("Comment", "comment@1:1", "src/flagged.js", {"segments": SEGMENTS, "coverage": FLAG}),
    ]
    for node in nodes:
        graph.upsert_node(node)
    for file_path, name in [("src/covered.js", "misc"), ("src/covered.js", "load"),
                            ("src/flagged.js", "comment@1:1")]:
        graph.upsert_edge(_contains(file_path, name))
    graph.commit()
    yield graph
    graph.close()


def _exported(nodes: list[dict], qualified_name: str) -> dict:
    """Return the exported node with this qualified name."""
    return next(node for node in nodes if node["qualified_name"] == qualified_name)


def _full_export(store: GraphStore, tmp_path) -> list[dict]:
    """Return the nodes graph.json holds after a full export."""
    path = tmp_path / "graph.json"
    export_json(store, path)
    return json.loads(path.read_text(encoding="utf-8"))["nodes"]


def test_full_export_gives_a_misc_node_its_segments_and_coverage(store, tmp_path):
    misc = _exported(_full_export(store, tmp_path), "src/covered.js::misc")

    assert (misc["segments"], misc["coverage_percent"]) == (SEGMENTS, 94.2)


def test_full_export_gives_a_flagged_file_its_coverage_flag(store, tmp_path):
    flagged = _exported(_full_export(store, tmp_path), "src/flagged.js")

    assert flagged["coverage"] == FLAG


def test_seeded_export_gives_a_misc_node_its_segments_and_coverage(store):
    nodes = export_graph_data(store, seed_files=["src/covered.js"])["nodes"]

    misc = _exported(nodes, "src/covered.js::misc")
    assert (misc["segments"], misc["coverage_percent"]) == (SEGMENTS, 94.2)


def test_seeded_export_gives_a_flagged_file_its_coverage_flag(store):
    nodes = export_graph_data(store, seed_files=["src/flagged.js"])["nodes"]

    assert _exported(nodes, "src/flagged.js")["coverage"] == FLAG


def test_misc_node_gets_only_its_two_keys_not_the_rest_of_extra(store, tmp_path):
    misc = _exported(_full_export(store, tmp_path), "src/covered.js::misc")

    assert set(misc) - CRG_NODE_KEYS == {"segments", "coverage_percent"}


def test_flagged_file_gets_only_the_flag_not_crg_extra(store, tmp_path):
    flagged = _exported(_full_export(store, tmp_path), "src/flagged.js")

    assert set(flagged) - CRG_NODE_KEYS == {"coverage"}


def test_unflagged_file_exports_as_crg_does(store, tmp_path):
    covered = _exported(_full_export(store, tmp_path), "src/covered.js")

    assert set(covered) == CRG_NODE_KEYS


@pytest.mark.parametrize("qualified_name", ["src/covered.js::load", "src/flagged.js::comment@1:1"])
def test_other_kinds_with_the_same_keys_export_as_crg_does(store, tmp_path, qualified_name):
    lookalike = _exported(_full_export(store, tmp_path), qualified_name)

    assert set(lookalike) == CRG_NODE_KEYS
