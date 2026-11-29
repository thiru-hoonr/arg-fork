# JavaScript rules

Fork rules for crg's `javascript`, `typescript` and `tsx` files, on top of crg 2.4.0.
Each rule fixes one known mistake crg makes when it extracts a file, and changes nothing else.
The rules run once per file in `CodeParser.parse_bytes`, after crg's own extraction; a rule that
fails leaves the file as crg parsed it and logs a warning.

| # | Rule | Fixes | Added |
|---|---|---|---|
| 1 | [callback-parameters](01-callback-parameters.md) | `id => …` stored as a Function | 2026-11-25 |
| 2 | [arrow-body-names](02-arrow-body-names.md) | `run(() => Name)` stored as a Function `Name` | 2026-11-27 |
| 3 | [object-property-functions](03-object-property-functions.md) | `{ size: (s) => … }` gives no Function | 2026-11-27 |
| 4 | [use-callback-functions](04-use-callback-functions.md) | `useCallback(fn)` gives no Function | 2026-11-27 |
| 5 | [private-class-members](05-private-class-members.md) | `#load() {…}` gives no Function | 2026-11-27 |
| 6 | [each-table-tests](06-each-table-tests.md) | `it.each(t)('x', fn)` stored as the inner call | 2026-11-27 |
| 7 | [runner-named-methods](07-runner-named-methods.md) | `/a/.test(s)` stored as a Test block | 2026-11-27 |
| 8 | [modified-runner-properties](08-modified-runner-properties.md) | `test.describe.skip('x', fn)` named `test:x` | 2026-11-27 |
| 9 | [test-named-functions](09-test-named-functions.md) | `const TestEmail = () => …` stored as a Test outside test files | 2026-11-27 |
| 10 | [exported-decorated-class-lines](10-exported-decorated-class-lines.md) | `@Dec() export class A` starts at the export line | 2026-11-27 |
| 11 | [reexport-imports](11-reexport-imports.md) | `export … from 'm'` gives no IMPORTS_FROM edge | 2026-11-27 |
| 12 | [import-equals-imports](12-import-equals-imports.md) | `import x = require('m')` gives no IMPORTS_FROM edge | 2026-11-27 |
| 13 | [minified-bundles](13-minified-bundles.md) | committed bundles parsed like source | 2026-11-27 |
| 14 | [file-level-constants](14-file-level-constants.md) | file-level `const MAX = 10` gives no node | 2026-11-27 |
| 15 | [new-expression-calls](15-new-expression-calls.md) | `new Foo()` gives no CALLS edge | 2026-11-28 |
| 16 | [type-argument-calls](16-type-argument-calls.md) | `await q<T>()` and ``styled.div<T>`…` `` give no CALLS edge | 2026-11-28 |
| 17 | [repeated-module-loads](17-repeated-module-loads.md) | a second `require`/`import()` of a module gives no IMPORTS_FROM edge | 2026-11-29 |
| 18 | [declaration-file-imports](18-declaration-file-imports.md) | an import of a module that is only a `.d.ts` keeps the raw specifier | 2026-11-29 |
| 19 | [referenced-tsconfig-aliases](19-referenced-tsconfig-aliases.md) | an import through an alias a referenced tsconfig declares keeps the raw specifier | 2026-11-29 |
| 20 | [global-builtin-receivers](20-global-builtin-receivers.md) | `Date.now()` bound to a repo function named `now` | 2026-11-29 |
| 21 | [new-expression-receiver-types](21-new-expression-receiver-types.md) | `const x = new X(); x.m()` bound by name alone, AMBIGUOUS or unbound | 2026-11-29 |
| 22 | [inherited-field-types](22-inherited-field-types.md) | `this.logger.log()` on a field a parent class types, bound by name alone or not at all | 2026-11-29 |
| 23 | [reexported-imports](23-reexported-imports.md) | a name a barrel imports and exports again (`import { X } …; export { X };`) binds to nothing | 2026-11-29 |
