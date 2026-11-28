# runtime-methods (nodes for methods only the Ruby runtime dump knows, graph.py / inheritance.py)

**What crg does wrong:** Ruby makes methods the source never spells out, from strings and loops.
crg has no node for them, so a call can never reach them, even when the runtime dump (change 12)
knows exactly where Ruby defined them (SYN-F-654):

```ruby
def self.config(mod, *accessors)            # lib/devise/models.rb
  accessors.each do |accessor|
    mod.class_eval <<-METHOD                 # line 37: one `def` per accessor, names filled in
      def #{accessor} ... end                # at run time
    METHOD
  end
end
```

The dump lists `Confirmable::ClassMethods#reconfirmable`, `Lockable::ClassMethods#unlock_in` and 32
more at `models.rb:37`; crg 2.4.0 with changes 1–12 has no node there.

**What this change does** (three parts):

1. `GraphStore._add_ruby_runtime_methods` (`graph.py`), run first in `resolve_bare_call_targets`:
   for each method the dump places at a `file:line` where the graph has no function of that name,
   it adds a Function there. Its owner is the class or module that every other class listing the
   method has among its ancestors (none such: no node). The place must be inside the file as it
   is now. The node carries `extra["ruby_runtime"]` and `extra["fork_rule"] = "runtime-methods"`.
   These nodes are deleted and made again from the dump on every run, so none outlives the dump
   that listed it.
2. Such a node is reached only through the dump: crg's same-name lookup (`_get_bare_endpoint_context`)
   and the class's own-method index (`InheritanceIndex._methods`) skip it. Without that, crg's
   usual evidence linked other calls of the same name to it (8 invented on devise).
3. `InheritanceIndex.ruby_runtime_method`: in a module, what the classes including it resolve now
   comes before the module's own entry, as `self` there is an object of such a class, which may
   override the method (an `alias` in `SignInOut`, overridden in `Helpers`).

All marked `crg-fork (SYN-F-654)`. Without a dump, nothing changes.

No twin: crg has no run-time input; the expected nodes and links follow the dump, written by hand.

**Tests:** `tests/test_ruby_call_reaches_a_method_only_the_dump_knows.py`: 10 tests, 5 fail without
the change (the link, the node's tag, a rebuild keeping one node, a node removed when the dump no
longer lists it, a node kept when no call needs resolving); the other 5 guard what must not happen
(no dump, a method the graph has, unrelated classes, a name-only link, a module's includer
override). Mutations: `lab/ruby-calls-changelog/runtime-nodes-scratch/mutate.log`, shared with
change 14: 21 mutations, each caught; two more are equivalent and noted in `mutate.py`.

## Results

Measured 2026-11-27 on crg 2.4.0, devise, against the calls devise's test suite really makes
(1,023), with the dump of devise's booted test app. **before** is crg 2.4.0 with changes 1–12,
**after** adds this change.

| repo | real calls | right (before → after) | missed (before → after) | invented (before → after) |
|---|---:|---:|---:|---:|
| devise | 1,023 | 728 → 752 | 295 → 271 | 52 → 53 |

No right link is lost.

- +24 right: "from an included module" 27 → 13 and "method made by a macro" 22 → 12, mostly calls
  to methods written from strings or loops (`models.rb:37`, `url_helpers.rb:49`).
- +1 invented: `strategies/authenticatable.rb:130` `self.password = …` now links to the setter
  `attr_accessor :password` makes, which is what Ruby runs; TracePoint records no call for a
  method `attr_accessor` makes, so the scorer counts it as invented.

**Timing:** the step runs after the parse; measured together with change 14 (see there): no change.

## Known limits

- The owner of a method listed only by unrelated classes is unclear, so it gets no node.
- A method the dump places in a test file is not in the dump (the dump leaves `test/` out).

## History

- 2026-11-27: added (SYN-F-654).
