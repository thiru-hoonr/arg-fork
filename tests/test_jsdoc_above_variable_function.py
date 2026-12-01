"""A JSDoc block directly above a function written as a value is that function's docstring.

crg 2.4.0 keeps the JSDoc of ``function load() {}`` but drops it for ``const load = () => {}``,
class field arrows and ``exports.load = function () {}``. Found on crm-prototype, where all 46
documented functions are arrows (SYN-F-616).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser

DOCUMENTED = {
    "arrow.js": "/** Loads a lead. */\nconst load = () => {};\n",
    "async_arrow.js": "/** Loads a lead. */\nconst load = async (id) => {};\n",
    "exported_arrow.js": "/** Loads a lead. */\nexport const load = () => {};\n",
    "function_expression.js": "/** Loads a lead. */\nconst load = function () {};\n",
    "let_arrow.js": "/** Loads a lead. */\nlet load = () => {};\n",
    "var_arrow.js": "/** Loads a lead. */\nvar load = () => {};\n",
    "typed_arrow.ts": "/** Loads a lead. */\nexport const load = (id: string): void => {};\n",
    "component.tsx": "/** Loads a lead. */\nexport const load = () => <div />;\n",
    "class_field.ts": "class Leads {\n  /** Loads a lead. */\n  load = () => {};\n}\n",
    "member_assignment.js": "/** Loads a lead. */\nexports.load = function () {};\n",
}

UNDOCUMENTED = {
    "blank_line.js": "/** Loads a lead. */\n\nconst load = () => {};\n",
    "plain_block_comment.js": "/* Loads a lead. */\nconst load = () => {};\n",
    "line_comment.js": "// Loads a lead.\nconst load = () => {};\n",
}


def _docstring_of_only_function(tmp_path: Path, name: str, source: str) -> str | None:
    path = tmp_path / name
    path.write_text(source)
    nodes, _ = CodeParser(tmp_path).parse_file(path)
    [function] = [node for node in nodes if node.kind == "Function"]
    return function.extra.get("docstring")


@pytest.mark.parametrize("name", sorted(DOCUMENTED))
def test_jsdoc_directly_above_is_the_docstring(tmp_path, name):
    docstring = _docstring_of_only_function(tmp_path, name, DOCUMENTED[name])

    assert docstring == "Loads a lead."


@pytest.mark.parametrize("name", sorted(UNDOCUMENTED))
def test_comment_that_is_not_attached_jsdoc_is_not_the_docstring(tmp_path, name):
    docstring = _docstring_of_only_function(tmp_path, name, UNDOCUMENTED[name])

    assert docstring is None
