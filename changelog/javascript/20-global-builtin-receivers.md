# global-builtin-receivers

**What crg does wrong:** crg writes `Date.now()` as a CALLS edge to the name `now`. Its `bare_call_target` resolver then binds that name to a function `now` in the same file or in one file the caller imports, and its parser binds it at once when `now` is imported, without looking at the receiver (SYN-F-671):

```ts
import { now } from './helpers';
const t = Date.now();   // crg: CALLS helpers.ts::now   fork: CALLS now, UNRESOLVED
```

`Date` there is the global built-in: the call reaches no function in the repository.

**What the rule does:** for each CALLS edge whose callee, as crg records it in `member_call`, starts with a JavaScript, browser or Node.js global (`Date`, `JSON`, `Math`, `Promise`, `console`, `document`, `window` …) that the file declares nowhere (no variable, parameter, destructuring, import, function, class or catch parameter of that name, read from the syntax tree), it points the edge back at the called name and adds crg's own marker `unresolved_targets: []`. crg's resolver skips an edge with that marker, and every crg reader counts it as unbound. The TESTED_BY edge a test writes back from the called name is changed the same way. Runs after every rule that adds or moves CALLS edges. Tagged `extra["fork_rule"] = "global-builtin-receivers"`.

There is no twin: no other way of writing `Date.now()` makes crg leave it unbound, so the tests' expected edges are written by hand (the plain name, UNRESOLVED), and each test runs a full build and crg's resolver passes. One crg test pinned the old binding and is updated with a comment naming this rule: `test_inherited_calls.py::test_setting_aside_the_callers_own_method_does_not_crown_another` (`Math.random()` is now UNRESOLVED, not AMBIGUOUS between two repo `random` methods).

**Code:** `code_review_graph/rules/javascript/global_receivers.py`
**Tests:** `tests/test_call_on_a_global_builtin_stays_unbound.py`

## Results

Measured 2026-11-29. Each cell is rules 1–19 (`lab/output/after-aliases/`) → rules 1–20 (`lab/output/after-globals/`), scored with `lab/notebooks/targets/calls-targets-aliases.ipynb` and `calls-targets-globals.ipynb` against scip-typescript.

| repo | bound, compiler says outside the repo | INFERRED right / not right |
|---|---|---|
| crm-prototype | 0 → 0 | 2 / 0 → 2 / 0 |
| nestjs-realworld-example-app | 0 → 0 | — |
| vue-element-admin | 2 → 1 | 3 / 1 → 3 / 0 |
| ghost | 410 → 242 | 11,265 / 420 → 11,265 / 253 |
| twenty | 736 → 686 | 2,889 / 757 → 2,889 / 709 |

- Every verdict that changes goes from 'bound, compiler says outside' to 'unbound, outside, correct': ghost 168, twenty 50, vue-element-admin 1. No right binding is lost, and no other verdict changes.
- No node or edge count changes; only targets and extra.

## Known limits

- A file that declares the global's name anywhere is left as crg made it, even where a call is outside that declaration's scope: twenty's DOM polyfill tests declare `document` in a few functions, so 21 `document.querySelector()` calls there stay bound.
- `this.window.fetch()` and other calls through a property are left alone: the receiver is not the global.
- Calls on local names (`map.get()`, `el.matches()`; ghost 137, twenty 561 wrong) and imported names need the receiver's type: not attempted.
- Speed: 2,000 ghost files parse in 35.48 s → 36.09 s (+0.31 ms/file, best of 3); only files with a call on a global are read for declarations.

## History

- 2026-11-29: added.
