#!/usr/bin/env python3
"""impact_map - what breaks if I change this file.

A coding agent with a memory of your codebase still needs one answer before it
edits anything: what else touches this. This builds the import graph for a
Python project from the source itself and answers that question, including the
transitive dependents and the tests that will run because of the change.

Usage:
    python3 impact_map.py . --changed app/billing/invoice.py
    python3 impact_map.py . --changed app/billing/invoice.py --depth 2
    python3 impact_map.py --selftest
"""
import argparse
import ast
import os
import sys
from collections import deque


def module_name(root, path):
    """The dotted module name a file would be imported as."""
    relative = os.path.relpath(path, root)
    if relative.endswith(".py"):
        relative = relative[:-3]
    parts = relative.split(os.sep)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(part for part in parts if part)


def parse_imports(path, name, known):
    """Resolve the modules this file imports, using only names inside the project."""
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
    except (SyntaxError, UnicodeDecodeError, OSError):
        return set()

    package = name.rsplit(".", 1)[0] if "." in name else ""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                candidate = alias.name
                if candidate in known:
                    found.add(candidate)
                else:
                    head = candidate.split(".")[0]
                    if head in known:
                        found.add(head)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".") if package else []
                if node.level > 1:
                    base = base[: len(base) - (node.level - 1)]
                prefix = ".".join(base)
                target = (prefix + "." + node.module) if node.module else prefix
            else:
                target = node.module or ""
            resolved = set()
            for alias in node.names:
                deeper = target + "." + alias.name
                if deeper in known:
                    resolved.add(deeper)
            if not resolved and target in known:
                resolved.add(target)
            found |= resolved
    return found


def build_graph(root):
    """Map each module to the project modules it imports."""
    known = set()
    files = {}
    for directory, _, names in os.walk(root):
        if any(part in directory for part in (".git", "node_modules", "__pycache__", ".venv")):
            continue
        for name in names:
            if not name.endswith(".py"):
                continue
            path = os.path.join(directory, name)
            module = module_name(root, path)
            if module:
                known.add(module)
                files[module] = path
    graph = {module: parse_imports(files[module], module, known) for module in files}
    return graph, files


def dependents(graph, target):
    """Every module that imports the target, directly or through others."""
    reverse = {}
    for module, imports in graph.items():
        for imported in imports:
            reverse.setdefault(imported, set()).add(module)

    seen = set()
    order = []
    queue = deque([(target, 0)])
    while queue:
        current, distance = queue.popleft()
        for dependent in sorted(reverse.get(current, ())):
            if dependent in seen or dependent == target:
                continue
            seen.add(dependent)
            order.append((dependent, distance + 1))
            queue.append((dependent, distance + 1))
    return order


def is_test(module):
    parts = module.split(".")
    return ("test" in parts[-1].lower() or parts[-1].startswith("test_")
            or "tests" in parts)


def report(root, changed, depth=None):
    graph, files = build_graph(root)
    target = module_name(root, os.path.join(root, changed)) if os.path.isabs(changed) \
        else module_name(root, os.path.join(root, changed))
    if target not in graph:
        return "no module %r in this project (looked for %s)" % (changed, target)

    impact = dependents(graph, target)
    if depth is not None:
        impact = [item for item in impact if item[1] <= depth]
    direct = [module for module, distance in impact if distance == 1]
    indirect = [module for module, distance in impact if distance > 1]
    tests = [module for module, _ in impact if is_test(module)]

    lines = ["%s is imported by %d file(s) in this project, directly or through others."
             % (target, len(impact))]
    if direct:
        lines.append("")
        lines.append("Direct (%d):" % len(direct))
        for module in direct:
            lines.append("  %s" % module)
    if indirect:
        lines.append("")
        lines.append("Through them (%d):" % len(indirect))
        for module in indirect:
            lines.append("  %s" % module)
    lines.append("")
    if tests:
        lines.append("Tests that will run because of this: %s" % ", ".join(sorted(tests)))
    else:
        lines.append("Tests that will run because of this: none found in the import graph.")
    return "\n".join(lines)


FILES = {
    "app/__init__.py": "",
    "app/billing/__init__.py": "",
    "app/billing/invoice.py": "import json\nfrom app.core import money\n",
    "app/billing/refund.py": "from app.billing.invoice import total\n",
    "app/core/__init__.py": "",
    "app/core/money.py": "import decimal\n",
    "app/api/__init__.py": "",
    "app/api/routes.py": "from app.billing import refund\nfrom app.core.money import format_amount\n",
    "tests/test_invoice.py": "from app.billing.invoice import total\n",
    "tests/test_api.py": "from app.api.routes import app\n",
}


def selftest():
    import tempfile
    root = tempfile.mkdtemp()
    for relative, body in FILES.items():
        path = os.path.join(root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)

    graph, _ = build_graph(root)
    assert "app.billing.invoice" in graph, sorted(graph)
    assert graph["app.billing.invoice"] == {"app.core.money"}, graph["app.billing.invoice"]
    assert graph["app.billing.refund"] == {"app.billing.invoice"}, graph["app.billing.refund"]

    impact = dependents(graph, "app.billing.invoice")
    names = [module for module, _ in impact]
    assert names[0] == "app.billing.refund", names
    assert "app.api.routes" in names, names
    assert "tests.test_invoice" in names, names
    assert "tests.test_api" in names, names
    assert "app.core.money" not in names, names

    text = report(root, "app/billing/invoice.py")
    assert "is imported by 4 file(s) in this project" in text, text
    assert "tests.test_invoice" in text, text

    limited = report(root, "app/billing/invoice.py", depth=1)
    assert "app.api.routes" not in limited, limited

    missing = report(root, "app/nope.py")
    assert "no module" in missing, missing
    print("all checks passed")


def main(argv):
    if "--selftest" in argv:
        selftest()
        return 0
    parser = argparse.ArgumentParser(description="Show what a change to one file reaches.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--changed", required=True)
    parser.add_argument("--depth", type=int, default=None)
    args = parser.parse_args(argv[1:])
    print(report(args.root, args.changed, args.depth))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
