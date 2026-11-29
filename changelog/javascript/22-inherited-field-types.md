# inherited-field-types

**What crg does wrong:** crg reads a field's type only from the calling class itself. A field a parent class declares, often in another file, has no type in the subclass, so a call on it is bound by name alone: unbound when no file the caller imports has the method, or bound to whichever imported class has a method of that name (SYN-F-673, category C1 of SYN-F-666):

```ts
// workspace.command-runner.ts
export class WorkspaceCommandRunner { protected logger: CommandLogger; }

// 2-44-...command.ts
export class SyncCommand extends ProvisionedWorkspaceCommandRunner {
  run() { this.logger.log('…'); }   // crg: CALLS log, UNRESOLVED      fork: CALLS logger.ts::CommandLogger.log
}
```

**What the rule does:** for each TypeScript class that extends another and calls a method on a field of `this` it does not declare itself, it follows the `extends` chain (the same file, or a named import crg resolves, up to 10 classes) to the nearest class that declares the field. If that declaration writes a type, and every type name it uses can be imported into the calling file without clashing with a name the file already gives another meaning, it reads the twin: the calling file with `declare <field>: <type as written>;` right after the subclass's `{` and the type's imports appended to the last import line, so no line moves. Each call the twin binds to a node (and the TESTED_BY a test writes back from it) takes the twin's binding and `extra`. Only call edges: the declaration and the imports also give the twin REFERENCES and IMPORTS_FROM edges the file does not have. Runs after new-expression-receiver-types. Tagged `extra["fork_rule"] = "inherited-field-types"`.

`_edges.py` gains `with_twin_call_bindings` (and `receiver`), moved out of new-expression-receiver-types and shared by both rules. `rules/__init__.py` lists `_resolve_module_to_file` among the crg internals the rules use.

The tests set `CRG_SERIAL_PARSE=1`: with 8 files or more `full_build` parses in worker processes, which neither the monkeypatched rule list nor the captured log reaches, so the "unchanged" tests would compare the rule with itself. The other rule test files build fewer files; each passes with serial parsing forced too.

**Code:** `code_review_graph/rules/javascript/inherited_fields.py`
**Tests:** `tests/test_call_on_an_inherited_typed_field_binds_to_its_class.py`

## Results

Measured 2026-11-29. Each cell is rules 1–21 (`lab/output/after-newvars/`) → rules 1–22 (`lab/output/after-inherited/`), scored with `lab/notebooks/targets/calls-targets-newvars.ipynb` and `calls-targets-inherited.ipynb` against scip-typescript.

| repo | right | missed | missed, among candidates | wrong | EXTRACTED right / not right | INFERRED right / not right |
|---|---|---|---|---|---|---|
| crm-prototype | 497 → 497 | 2 → 2 | 3 → 3 | 0 → 0 | 495 / 0 → 495 / 0 | 2 / 0 → 2 / 0 |
| nestjs-realworld-example-app | 40 → 40 | 0 → 0 | 0 → 0 | 0 → 0 | 40 / 0 → 40 / 0 | — |
| vue-element-admin | 110 → 110 | 0 → 0 | 0 → 0 | 0 → 0 | 107 / 1 → 107 / 1 | 3 / 0 → 3 / 0 |
| ghost | 98,316 → 98,316 | 3,653 → 3,653 | 1,793 → 1,794 | 177 → 177 | 87,591 / 171 → 87,592 / 171 | 10,725 / 248 → 10,724 / 248 |
| twenty | 179,994 → 181,210 | 2,330 → 1,117 | 378 → 375 | 131 → 131 | 177,575 / 108 → 178,847 / 108 | 2,419 / 709 → 2,363 / 709 |

- twenty: 1,216 new right bindings (1,213 missed, 3 ambiguous); 56 right calls go from INFERRED to EXTRACTED. No right binding is lost.
- ghost: 1 right call INFERRED → EXTRACTED. ghost's inherited fields are mostly JavaScript (no types).
- A few 'compiler unsure' / 'not indexed' calls flip between bound and unbound in both directions (ghost 10, twenty 12); the same flips appear between the rules 1–20 and 1–21 builds, so they are build-to-build noise, not this rule.
- Whole-file twin check: 362 changed files (1,273 edges), 0 differ from the twin apart from the twin's REFERENCES and IMPORTS_FROM on the edited lines.

## Known limits

- JavaScript: no type declarations, so no twin (ghost's 82 `this.service.x()` fields set in a method).
- A parent declared in a `.d.ts` file is not found: crg resolves no import to one while it parses.
- A parent brought in by a default import, written as an expression (`ns.Base`, `mixin(Base)`), or more than 10 classes up is not followed.
- A field typed with a global or package type (`Array<T>`, `Logger` from `@nestjs/common`) is left alone: the caller cannot be given the same import from a path crg resolves.
- Longer chains (`this.a.b.m()`) need the type of `b`: not attempted.
- Speed: 2,000 ghost files parse in 43.85 s → 44.67 s (+0.41 ms/file, best of 3); only classes that call a method on an inherited field read their parents.

## History

- 2026-11-29: added.
