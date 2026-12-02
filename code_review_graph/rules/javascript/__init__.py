"""Rules for the JavaScript family: crg's ``javascript``, ``typescript`` and ``tsx`` files."""

from __future__ import annotations

from .._rule import Rule
from .arrow_bodies import drop_arrow_body_functions
from .callback_parameters import drop_callback_parameter_functions
from .constructor_injects import add_constructor_injects
from .declaration_imports import resolve_declaration_file_imports
from .default_export_names import bind_default_export_names
from .each_tables import store_each_tables_as_the_outer_call
from .exported_decorated_classes import start_exported_decorated_classes_at_their_decorator
from .file_constants import add_file_level_constants
from .global_receivers import leave_global_builtin_calls_unbound
from .import_equals import add_import_equals_imports
from .inherited_fields import type_inherited_fields
from .minified_bundles import drop_minified_bundle_contents
from .new_expression_receivers import type_new_expression_receivers
from .new_expressions import add_new_expression_calls
from .object_properties import add_object_property_functions
from .private_members import add_private_class_members
from .reexported_imports import bind_reexported_imports
from .reexports import add_reexport_imports
from .referenced_tsconfig_aliases import resolve_referenced_tsconfig_aliases
from .repeated_loads import add_repeated_module_loads
from .runner_named_methods import store_runner_named_methods_as_calls
from .runner_property_modifiers import name_modified_runner_properties_after_the_property
from .test_named_functions import store_test_named_functions_as_functions
from .type_argument_calls import add_misparsed_type_argument_calls
from .use_callback import add_use_callback_functions

# The rules that remove crg's wrong Functions run first, so the rule that adds Functions sees only
# crg's real ones; `size: state => …` needs that order: it loses `state` before it gains `size`.
RULES: tuple[Rule, ...] = (
    # Add the call edges crg misses, first: they compare crg's own edges with a twin's, and the
    # rules after them then move or drop these edges as they do crg's.
    add_new_expression_calls,
    add_misparsed_type_argument_calls,
    # Gives `it.each(t)('x', fn)` its whole call before the Function rules look for the block
    # around a callback in `fn`: they find that block by the lines it spans.
    store_each_tables_as_the_outer_call,
    # Turns false Test blocks back into calls before any rule looks for the block around a call.
    store_runner_named_methods_as_calls,
    # Renames `test.describe.skip('x', fn)` from crg's `test:x` to `describe:x`.
    name_modified_runner_properties_after_the_property,
    drop_callback_parameter_functions,
    drop_arrow_body_functions,
    # Adds the private members crg's twin has before the rules that add Functions inside them look
    # for their owner.
    add_private_class_members,
    add_object_property_functions,
    # Adds Functions like add_object_property_functions; runs after it so it takes the calls that
    # rule leaves with the component.
    add_use_callback_functions,
    # After the rules that add Functions: crg's name test makes `{ TestLoad: () => … }` a Test too.
    store_test_named_functions_as_functions,
    # Moves Classes only; the Function rules neither read nor change Class lines.
    start_exported_decorated_classes_at_their_decorator,
    # Adds IMPORTS_FROM edges only; no rule before it reads or changes them.
    add_reexport_imports,
    # Adds IMPORTS_FROM edges only, like the re-export rule; no rule before it reads them.
    add_import_equals_imports,
    # Adds the IMPORTS_FROM edge of each load crg merged into another load of the same module.
    add_repeated_module_loads,
    # Resolves imports through a referenced tsconfig's aliases, after every rule that adds
    # IMPORTS_FROM edges and before the declaration rule, which then sees only what is left.
    resolve_referenced_tsconfig_aliases,
    # Resolves IMPORTS_FROM edges to declaration files, after every rule that adds them.
    resolve_declaration_file_imports,
    # Binds calls on a variable made with `new` as the typed twin does; after every rule that adds
    # or moves CALLS edges or resolves imports, so the twin, read through them, binds as the file.
    type_new_expression_receivers,
    # Binds calls on a field a parent class types, as the twin that declares it does; like the
    # rule before it, after every rule that adds or moves CALLS edges or resolves imports.
    type_inherited_fields,
    # Binds calls on names a barrel imports and exports again, as the twin that imports them
    # from their origin does; after every rule that adds or moves CALLS edges or resolves imports.
    bind_reexported_imports,
    # Binds calls on a default export taken under another name, as the twin that uses the
    # export's own name does; after every rule that adds or moves CALLS edges.
    bind_default_export_names,
    # Marks calls on a global built-in unbound, after every rule that adds or moves CALLS edges.
    leave_global_builtin_calls_unbound,
    # Adds Constant nodes, which no other rule reads; runs before the bundle rule so a bundle
    # loses them too.
    add_file_level_constants,
    # Adds INJECTS edges only, from crg's Class nodes and REFERENCES edges, which no rule before
    # it removes; runs before the bundle rule so a bundle loses them too.
    add_constructor_injects,
    # Runs last: the rules before it re-read the source and add nodes and edges, and a bundle
    # keeps only its File node.
    drop_minified_bundle_contents,
)
