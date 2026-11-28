# jsdoc-on-variable-functions

**What crg does wrong:** crg 2.4.0 stores JSDoc as the `docstring` of `function load() {}` but drops it for `const load = () => {}`, `let`, function expressions, class-field arrows and `exports.load = function () {}`.

**What this change does:** the three extractors for those shapes call crg's own `_get_docstring_summary`, as the `function` path already does (6 lines).

**Code:** `code_review_graph/parser.py` (`_extract_js_var_functions`, `_extract_js_field_function`, `_extract_js_member_functions`)
**Tests:** `tests/test_jsdoc_above_variable_function.py`

## Results

Measured 2026-11-28 with changes 1–13 on crg 2.4.0, compared with the reference parser (`lab/notebooks/comments/docstring_check.py`). **expected** is every `/** */` block the reference finds on its own line directly above a named function or class, with no blank line between; **right** is a crg node on that line, with that name, that carries a docstring; **missed** is expected but without a docstring in crg; **invented** is a crg docstring the reference does not expect. **before** is the code without this change (change 12), **after** with it.

**JSDoc docstrings**

| repo | expected | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| crm-prototype | 46 | 0 → 46 | 46 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 40 | 40 → 40 | 0 → 0 | 1 → 1 |
| ghost | 5,886 | 4,918 → 5,565 | 968 → 321 | 0 → 0 |
| twenty | 99 | 88 → 98 | 11 → 1 | 1 → 1 |

The gains (crm +46, ghost +647, twenty +10) equal those measured on 2026-11-25 with this change alone on crg 2.4.0, so it does not depend on changes 1–12. The expected totals are larger than that day's (ghost 5,050, twenty 29) because classes and class methods are counted too, not only functions.

Not changed by this change:

- Comment nodes, File CONTAINS Comment and Comment DOCUMENTS: not re-measured; this change only adds a `docstring` to Function nodes, which the comment code does not read.
- vue's 1 invented is `src/utils/request.js:45`, a callback parameter `response =>` that crg makes into a Function (the callback-parameter rule on the rules branch removes it).
- twenty's 1 missed and 1 invented are the same class, `ApplicationConnectionsController`: crg starts an exported decorated class on its `class` line (39), the reference on its first decorator (32). The fork rule `start_exported_decorated_classes_at_their_decorator` fixes that.
- ghost's 321 still missed are mostly functions crg never creates (on 2026-11-25, 296 of the 300 then missed were object-property arrows, class methods, property assignments, wrapped functions and declarations crg has no node for).

## History

- 2026-11-26: added (SYN-F-616).
