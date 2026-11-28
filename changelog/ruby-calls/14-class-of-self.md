# class-of-self (rule `class-of-self-receivers`, class methods in the runtime dump)

**What crg does wrong:** in an instance method, `self.class.x` calls a method of the object's class
itself. crg 2.4.0 stores the call with no receiver, as a call named `x`, and with changes 1–13 it
stays unlinked (SYN-F-654):

```ruby
module Confirmable
  def pending_reconfirmation?
    self.class.reconfirmable && unconfirmed_email.present?   # a class method of the model,
  end                                                        # written by a config macro
end
```

**What this change does** (three parts):

1. Rule `class-of-self-receivers` (`rules/ruby/class_of_self_receivers.py`, after
   `self-receivers` in `RULES`): marks each call written `self.class.x` with
   `receiver: self.class` and gives it its plain name.
2. The dump records each class's class-side methods too: `class_methods`, from its singleton
   class, as Ruby resolves them (`boot_dump.rb`). `GraphStore._ruby_runtime` checks their files'
   hashes the same way as `methods`.
3. `GraphStore._class_backed_candidates` (`graph.py`) and
   `InheritanceIndex.ruby_runtime_class_method` (`inheritance.py`): a Ruby call on `self.class`
   takes the dump's class method of the caller's class; in a module, the one method the classes
   including it resolve (modules that include it are not classes, and are skipped). No answer:
   crg's usual evidence, as before. Marked `crg-fork (SYN-F-654)`.

Without a dump, the call is marked but resolves as before.

No twin: crg has no run-time input; the expected links follow the dump, written by hand.

**Other files:** `rules/__init__.py` lists the `receiver: self.class` key among the crg internals
rules rely on.

**Tests:** `tests/test_ruby_call_on_the_class_of_self.py`: 11 tests, 3 fail without the change (the
rule's mark and tag, the link in a class, the link in a module); the other 8 guard what must not
change (another object's class, another method of self, `self.x`, no dump, includers that
disagree, a module among the includers, an instance method, a changed file). 21 mutations of
changes 13 and 14, each caught (`lab/ruby-calls-changelog/runtime-nodes-scratch/mutate.log`); two
more are equivalent and noted in `mutate.py`.

## Results

Measured 2026-11-27 on crg 2.4.0, devise, against the calls devise's test suite really makes
(1,023), with the dump of devise's booted test app (now with `class_methods`). **before** is crg
2.4.0 with changes 1–13, **after** adds this change.

| repo | real calls | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| devise | 1,023 | 752 → 775 | 271 → 248 | 53 → 53 |

No right link is lost and nothing is invented.

- +23 right, all "called on an object" (126 → 103): `self.class.reconfirmable`,
  `self.class.maximum_attempts`, `self.class.remember_for` and the other config readers the model
  modules call, reaching `models.rb:37` through the nodes of change 13.
- Calls through a variable holding a class (`klass.pepper`, `resource_class.authentication_keys`)
  stay missed: the variable's value is not known statically.

**Timing:** devise build with post-processing, 2.2–2.4 s at changes 1–12 and 2.2–2.3 s with changes
13 and 14 (three runs each; one 3.6 s outlier at 1–12).

## Known limits

- Only `self.class.x` is read; `self.class::X` constants and calls through a variable holding a
  class are not.
- The dump must be made again (with `class_methods`) for this change to answer anything.

## History

- 2026-11-27: added (SYN-F-654).
