# default-export-names

**What crg does wrong:** a file can take a module's default export under any local name. crg names the call's target by that local name, which is no node, so the call binds to nothing (SYN-F-675):

```js
// users-service.js
class UsersService { static create() {} }
module.exports = UsersService;

// a.js
const Users = require('./users-service');
new Users();       // crg: CALLS Users, UNRESOLVED     fork: CALLS users-service.js::UsersService
Users.create();    // crg: CALLS create, UNRESOLVED    fork: CALLS users-service.js::UsersService.create
```

**What the rule does:** for each `import X from 'm'` and each `const X = f('m')` (a call whose first string argument names a module, as `require` does), it reads the file crg resolves the module to and finds the name its default export is declared under: `export default class N`, `export default function n`, `export default N;`, `module.exports = N;` or `module.exports = class N {}`, where `N` is a class, a function, or a variable holding one (not `const N = require(…)`, which is no node there). If `N` differs from the local name, is used nowhere in the calling file, and the local is never written as a shorthand property (`{ Users }`), it reads the twin: the calling file with every identifier and type name `X` renamed to `N`, so words change and no line moves. Each call the twin binds to a node, and the TESTED_BY a test writes back from it, takes the twin's binding and `extra`; the file's calls are matched to the twin's through the rename. Only call edges are taken. Runs after reexported-imports. Tagged `extra["fork_rule"] = "default-export-names"`.

Shared code: `with_twin_call_bindings` takes a `renames` map (a file's call `Users.create` is the twin's `UsersService.create`). `_syntax.py` gains `parse_file`, `language_of`, `declares_at_top` and `text_or_empty`, moved out of reexported-imports.

**Code:** `code_review_graph/rules/javascript/default_export_names.py`
**Tests:** `tests/test_call_on_a_default_export_under_another_name_binds.py`

## Results

Measured 2026-11-30. Each cell is rules 1–23 (`lab/output/after-reexports/`) → rules 1–24 (`lab/output/after-defaults/`), scored with `lab/notebooks/targets/calls-targets-reexports.ipynb` and `calls-targets-defaults.ipynb` against scip-typescript.

The scorer matches crg's call to the compiler's by line and **name**, and this rule changes the target's name (`Users` → `UsersService`): 375 calls the rule changes are not matched and show as 'no call in reference'. The table counts them matched by file and line instead (see the bullets).

| repo | right | missed | missed, among candidates | wrong | EXTRACTED right / not right | INFERRED right / not right |
|---|---|---|---|---|---|---|
| crm-prototype | 497 → 498 | 2 → 1 | 3 → 3 | 0 → 0 | 495 / 0 → 496 / 0 | 2 / 0 → 2 / 0 |
| nestjs-realworld-example-app | 40 → 40 | 0 → 0 | 0 → 0 | 0 → 0 | 40 / 0 → 40 / 0 | — |
| vue-element-admin | 110 → 110 | 0 → 0 | 0 → 0 | 0 → 0 | 107 / 1 → 107 / 1 | 3 / 0 → 3 / 0 |
| ghost | 98,531 → 98,818 | 3,291 → 3,007 | 1,941 → 1,941 | 177 → 174 | 87,807 / 171 → 88,094 / 168 | 10,724 / 248 → 10,724 / 248 |
| twenty | 181,229 → 181,229 | 1,098 → 1,098 | 375 → 375 | 131 → 131 | 178,866 / 108 → 178,866 / 108 | 2,363 / 709 → 2,363 / 709 |

- ghost: 284 missed → right (5 matched by name, 279 matched by file and line), 3 wrong → right; crm-prototype: 1 missed → right. No right binding is lost.
- Of the 375 renamed calls, 90 the compiler cannot judge: 71 'compiler unsure', 19 'through a value' (e.g. `getPostsService()` now bound to `posts-service-instance.js::getPostServiceInstance`, the arrow that module exports, which the compiler reports only as a local value); 2 stay unbound.
- A few 'compiler unsure' / 'not indexed' calls flip between bound and unbound in both directions, the same build-to-build noise as for rules 21–23.
- Whole-file twin check: 66 changed files (694 edges), no node or call edge differs from the twin; in 3 files a REFERENCES edge differs, which the rule leaves by design; 57 call edges the twin leaves unbound are kept as crg made them.

## Known limits

- JavaScript has no types: `const u = new Users(); u.add()` binds `new Users()`, but `u.add()` stays as crg made it, in the twin too.
- A local written as a shorthand property (`{ Users }`), or a file that already uses the export's name, is left alone.
- A module that only passes on another module's export (`module.exports = require('./x')`, or `const N = require('./x'); module.exports = N;`) is left alone.
- Speed: 2,000 ghost files parse in 50.22 s → 53.67 s (+1.73 ms/file, best of 3).

## History

- 2026-11-30: added.
- 2026-11-30: the scorer now pairs a renamed call by position and reports the written name (SYN-F-678). Rescored with it, rules 1–23 → 1–24 give the same changes as the table (ghost 284 missed → right, 3 wrong → right; crm-prototype 1 missed → right); the baseline is higher because 310 calls rules 1–23 already bound to a differently named target now pair too (ghost right 98,841 → 99,128).
