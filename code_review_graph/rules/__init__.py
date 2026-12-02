"""Post-parse rules of this fork: each corrects one known extraction error in a parsed file.

:meth:`CodeParser.parse_bytes` calls :func:`apply` once per file, before the file is stored.
Rules rely on these crg internals; check each when rebasing the fork onto a new crg release:
``CodeParser._get_parser``, ``_node_qualified``, ``_qualify``, ``_get_params``,
``_get_return_type``, ``_get_docstring_summary``, ``_resolve_call_targets``, ``_repo_root``,
``_get_test_description`` (a test block's description: its call's first string argument),
``_extract_imports`` (reads the module from a string child of the node it is given, and the
line and ``type`` keyword from that node), ``_js_import_is_type_only``,
``_tsconfig_resolver.keeps_empty_imports``, ``_tsconfig_resolver._parse_tsconfig`` (a config's
options after ``extends``, with the ``_base_url_dir`` and ``_paths_dir`` anchors),
``_tsconfig_resolver._strip_jsonc_comments``, ``_tsconfig_resolver._match_and_probe``,
``tsconfig_resolver._TSCONFIG_NAMES`` (which config the resolver picks in a directory),
``_is_test_path``, ``_resolve_module_to_file`` (the file an import's module resolves to),
``_get_member_call_receiver_method``, ``_get_js_member_call_name``, ``_resolve_call_target``,
``_collect_file_scope``, ``_collect_typed_call_targets``, ``_apply_typed_call_targets``,
``parser._is_test_function``, ``parser._TEST_RUNNER_NAMES``,
``CodeParser._TEST_MODIFIER_SUFFIXES``, how ``_extract_bytes`` makes TESTED_BY edges (and that it
runs no rule, so a twin source is read as crg reads it), and how
crg names a test block (``describe('x', …)`` on line 3 is ``describe:x@L3``), and how
``_extract_ts_type_reference`` writes the REFERENCES edge of a TypeScript type name (on the
name's line, to ``file::Name`` when crg resolves it, else the bare name).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from . import javascript

if TYPE_CHECKING:
    from ..parser import CodeParser, EdgeInfo, NodeInfo

logger = logging.getLogger(__name__)

# crg's names for the languages the JavaScript rules apply to.
_JAVASCRIPT_FAMILY = frozenset({"javascript", "typescript", "tsx"})


def apply(
    parser: CodeParser,
    path: Path,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Run the JavaScript rules on a JavaScript-family file; a failing rule changes nothing."""
    if language not in _JAVASCRIPT_FAMILY:
        return nodes, edges
    for rule in javascript.RULES:
        try:
            nodes, edges = rule(parser, language, source, nodes, edges)
        except Exception:  # a correction must never cost the file its parse
            logger.warning("fork rule %s failed on %s", rule.__name__, path, exc_info=True)
    return nodes, edges
