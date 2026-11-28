"""Rules for the JavaScript family: crg's ``javascript``, ``typescript`` and ``tsx`` files."""

from __future__ import annotations

from .._rule import Rule
from .arrow_bodies import drop_arrow_body_functions
from .callback_parameters import drop_callback_parameter_functions
from .object_properties import add_object_property_functions
from .private_members import add_private_class_members
from .use_callback import add_use_callback_functions

# The rules that remove crg's wrong Functions run first, so the rule that adds Functions sees only
# crg's real ones; `size: state => …` needs that order: it loses `state` before it gains `size`.
RULES: tuple[Rule, ...] = (
    drop_callback_parameter_functions,
    drop_arrow_body_functions,
    # Adds the private members crg's twin has before the rules that add Functions inside them look
    # for their owner.
    add_private_class_members,
    add_object_property_functions,
    # Adds Functions like add_object_property_functions; runs after it so it takes the calls that
    # rule leaves with the component.
    add_use_callback_functions,
)
