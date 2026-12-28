# impact_map

What breaks if I change this file.

A coding agent with a memory of your codebase still needs one answer before it
edits anything: what else touches this. This builds the import graph for a
Python project from the source itself and answers that question, including the
files that reach it through others and the tests that will run because of the
change.

```
$ python3 impact_map.py . --changed app/billing/invoice.py
app.billing.invoice is imported by 4 file(s) in this project, directly or through others.

Direct (2):
  app.billing.refund
  tests.test_invoice

Through them (2):
  app.api.routes
  tests.test_api

Tests that will run because of this: tests.test_api, tests.test_invoice
```

## How it works

It walks the project, names each file the way Python would import it
(`app/billing/invoice.py` is `app.billing.invoice`), and parses every import
with `ast`, so it reads the code rather than matching text. Imports are resolved
against the project's own modules only, which is what keeps standard library and
third-party imports out of the answer. Relative imports (`from ..core import
money`) resolve against the file's package.

The graph is then inverted, and the changed file's dependents are collected
breadth first, so the output separates the files that import it directly from
the ones that reach it through those.

`--depth` limits how far to follow, which is useful when a shared module has a
hundred dependents and only the first ring matters.

## Why the distinction matters

A direct dependent has to be read before the change. An indirect one only has to
be read if the change alters what the direct dependent passes on. Reporting them
separately is the difference between a list an agent can act on and a list of
every file in the repository.

## Run it

```
python3 impact_map.py . --changed app/billing/invoice.py
python3 impact_map.py . --changed app/core/money.py --depth 1
python3 impact_map.py --selftest
```

The self-test builds its own small project in a temp directory, so it needs
nothing beside this file. Python 3 standard library only, no dependencies.

## What it is not

It reads imports, not call sites: a module that receives an object from
somewhere else is invisible to it. It is a fast first answer, not a proof.

Built by Deepak Adhikari.
