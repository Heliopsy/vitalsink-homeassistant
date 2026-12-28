"""Fail when a scenario of the spec has no test, or a test names one that does not exist.

A test names it in a comment: "# spec: <capability>/<requirement>: <scenario>".
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECS = [p for p in ROOT.glob("openspec/**/spec.md") if "archive" not in p.parts]
    *ROOT.glob("openspec/specs/*/spec.md"),
    *ROOT.glob("openspec/changes/[!a]*/specs/*/spec.md"),
]

scenarios = {}
for path in SPECS:
    requirement = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("### Requirement: "):
            requirement = line.removeprefix("### Requirement: ")
        elif line.startswith("#### Scenario: "):
            name = line.removeprefix("#### Scenario: ")
            scenarios[f"{path.parent.name}/{requirement}: {name}"] = 0

unknown = []
for path in sorted(ROOT.glob("tests/test_*.py")):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if match := re.match(r"\s*# spec: (.+)", line):
            if match[1] in scenarios:
                scenarios[match[1]] += 1
            else:
                unknown.append(f"tests/{path.name}:{number}: no scenario {match[1]!r}")

missing = [name for name, count in scenarios.items() if not count]
print(f"{len(scenarios) - len(missing)} of {len(scenarios)} scenarios have a test")
print("\n".join([*(f"no test: {name}" for name in missing), *unknown]))
sys.exit(bool(missing or unknown))
