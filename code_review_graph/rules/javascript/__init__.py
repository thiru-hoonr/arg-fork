"""Rules for the JavaScript family: crg's ``javascript``, ``typescript`` and ``tsx`` files."""

from __future__ import annotations

from .._rule import Rule
from .arrow_bodies import drop_arrow_body_functions
from .callback_parameters import drop_callback_parameter_functions

RULES: tuple[Rule, ...] = (
    drop_callback_parameter_functions,
    drop_arrow_body_functions,
)
