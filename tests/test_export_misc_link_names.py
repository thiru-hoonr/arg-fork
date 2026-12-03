"""graph.json names what a function reads from its file's Misc node, and nothing else new on edges.

The misc-node notebook (codemap-tasks/misc-share) links a function to its file's Misc node with a
``REFERENCES`` edge whose ``extra`` is ``{"source": "misc-node", "names": [...]}``. crg's
``edge_to_dict`` keeps only the ambiguous and unresolved targets from ``extra``, so these tests pin
that the export adds ``names`` on exactly those edges, in both the full and the seeded export.
"""

from __future__ import annotations

import json

import pytest

from code_review_graph.exports import export_json
from code_review_graph.graph import GraphStore
from code_review_graph.parser import EdgeInfo, NodeInfo
from code_review_graph.visualization import export_graph_data

FILE = "src/archive.js"
MISC = f"{FILE}::misc"
LOAD = f"{FILE}::load"
SAVE = f"{FILE}::save"
NAMES = ["Archive", "ERROR_CODES"]
# The keys crg's export gives every resolved edge; these tests check that nothing else is added.
CRG_EDGE_KEYS = {"id", "kind", "source", "target", "file_path", "line", "confidence",
                 "confidence_tier"}


def _node(kind: str, name: str, line_start: int, line_end: int) -> NodeInfo:
    """Return a JavaScript node in FILE."""
    return NodeInfo(kind=kind, name=name, file_path=FILE, line_start=line_start,
                    line_end=line_end, language="javascript", extra={})


def _edge(kind: str, source: str, target: str, extra: dict) -> EdgeInfo:
    """Return an edge in FILE with the given extra."""
    return EdgeInfo(kind=kind, source=source, target=target, file_path=FILE, line=1, extra=extra)


@pytest.fixture
def store(tmp_path):
    """A file with a Misc node, a function linked to it, and edges that look like the link."""
    graph = GraphStore(tmp_path / "graph.db")
    for node in [_node("File", FILE, 1, 40), _node("Misc", "misc", 1, 40),
                 _node("Function", "load", 10, 20), _node("Function", "save", 22, 30)]:
        graph.upsert_node(node)
    for edge in [
        _edge("REFERENCES", LOAD, MISC, {"source": "misc-node", "names": NAMES}),  # the link
        _edge("CONTAINS", FILE, MISC, {"source": "misc-node"}),  # the notebook's, no names
        _edge("REFERENCES", SAVE, LOAD, {"names": NAMES}),  # crg's kind, not the notebook's
        _edge("CALLS", SAVE, MISC, {"source": "misc-node", "names": NAMES}),  # not a link kind
    ]:
        graph.upsert_edge(edge)
    graph.commit()
    yield graph
    graph.close()


def _exported(edges: list[dict], kind: str, source: str, target: str) -> dict:
    """Return the exported edge of this kind between these two nodes."""
    return next(edge for edge in edges
                if (edge["kind"], edge["source"], edge["target"]) == (kind, source, target))


def _full_export(store: GraphStore, tmp_path) -> list[dict]:
    """Return the edges graph.json holds after a full export."""
    path = tmp_path / "graph.json"
    export_json(store, path)
    return json.loads(path.read_text(encoding="utf-8"))["edges"]


def test_full_export_names_what_a_function_reads_from_misc(store, tmp_path):
    link = _exported(_full_export(store, tmp_path), "REFERENCES", LOAD, MISC)

    assert link["names"] == NAMES


def test_seeded_export_names_what_a_function_reads_from_misc(store):
    edges = export_graph_data(store, seed_files=[FILE])["edges"]

    assert _exported(edges, "REFERENCES", LOAD, MISC)["names"] == NAMES


def test_link_gets_only_its_names_not_the_rest_of_extra(store, tmp_path):
    link = _exported(_full_export(store, tmp_path), "REFERENCES", LOAD, MISC)

    assert set(link) - CRG_EDGE_KEYS == {"names"}


@pytest.mark.parametrize(("kind", "source", "target"), [
    ("CONTAINS", FILE, MISC),
    ("REFERENCES", SAVE, LOAD),
    ("CALLS", SAVE, MISC),
])
def test_other_edges_export_as_crg_does(store, tmp_path, kind, source, target):
    edge = _exported(_full_export(store, tmp_path), kind, source, target)

    assert set(edge) == CRG_EDGE_KEYS
