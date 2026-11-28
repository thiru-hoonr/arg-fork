# Ruby calls

Ruby call links that crg 2.4.0 gets wrong, fixed by fork rules in `code_review_graph/rules/ruby/`.
Each rule reads crg's own tree-sitter tree after the file is parsed; if a rule raises, the file
keeps crg's nodes and edges and a warning is logged. Findings: SYN-F-625, SYN-F-627, SYN-F-629,
SYN-F-630, SYN-F-631, SYN-F-632, SYN-F-633.

Results are measured on devise (`heartcombo/devise` @ `05811fb`) against the calls its own test
suite really makes: the suite (878 runs, 0 failures) runs with Ruby's `TracePoint` on `:call`,
which records every caller line and the definition of the method that ran, and with `Coverage`,
which records the lines that ran. A link counts once per (call line, method definition), on the
68 non-test files Ruby's parser reads. A link on a line that never ran is not judged.

crg has no twin for these calls: it links `<receiver>.name` to the same file's `def name` whatever
the receiver is, and stores `self.x = v` as a call to the getter `x`. The expected graphs in the
tests are written by hand (approved by Thiru, 2026-11-26).
Change 3 has a twin, the same call written `name()`: its expected graphs are crg's graphs for
the twin.

| # | Change | Fixes | Added |
|---|---|---|---|
| 1 | [setter-assignments](01-setter-assignments.md) | an attribute assignment linked to the getter | 2026-11-26 |
| 2 | [class-receiver-calls](02-class-receiver-calls.md) | a call on a class linked to an instance method of the caller's file | 2026-11-26 |
| 3 | [bare-name-calls](03-bare-name-calls.md) | a method called by its bare name (`resource`) stored as no call | 2026-11-26 |
| 4 | [macro-methods](04-macro-methods.md) | no Function for a method a class-body macro makes (`mattr_accessor`, `delegate`, `attr_reader`, …) | 2026-11-26 |
| 5 | [eval-strings](05-eval-strings.md) | code in a `class_eval` / `module_eval` / `instance_eval` string stored as a string (twin: the code written in place) | 2026-11-26 |
| 6 | [setter-definitions](06-setter-definitions.md) | no Function for a setter (`def resource=`), so no setter call can link | 2026-11-26 |
| 7 | [constant-receivers](07-constant-receivers.md) | a library call on a class (`Devise.paranoid`) carries no class, so crg cannot follow it to another file | 2026-11-27 |
| 8 | [class-hierarchy](08-class-hierarchy.md) | a Ruby class has no parents for crg, so a call on `self` never reaches an inherited or included method | 2026-11-27 |
| 9 | [super-calls](09-super-calls.md) | Ruby `super` stored as no call, so a method never reaches the parent method it extends | 2026-11-27 |
| 10 | [ancestor-order](10-ancestor-order.md) | crg walks a Ruby class's parents as multiple inheritance, so a class with an included module and a parent outside the graph gets no inherited method | 2026-11-27 |
| 11 | [module-includers](11-module-includers.md) | a call in a Ruby module to a method only the classes including it declare stays unlinked | 2026-11-27 |
| 12 | [runtime-dump](12-runtime-dump.md) | modules a Ruby app includes at run time (`on_load`, `devise :…`) are invisible to crg; an optional dump of the booted app gives Ruby's own answer | 2026-11-27 |
| 13 | [runtime-methods](13-runtime-methods.md) | a method Ruby makes from a string or a loop has no node, so no call reaches it, though the runtime dump knows where it is | 2026-11-27 |
| 14 | [class-of-self](14-class-of-self.md) | a call on `self.class` is stored with no receiver, so a class method of the model is never reached | 2026-11-27 |
