"""Load runbooks (Markdown with YAML front matter) and split them into sections."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

DEFAULT_DIR = Path(__file__).parent / "runbooks"
_OPS = {
    ">=": lambda a, b: a >= b,
    ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b,
    "<": lambda a, b: a < b,
    "==": lambda a, b: a == b,
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@dataclass
class Runbook:
    id: str
    title: str
    service: str
    severity: dict
    namespaces: list[str] = field(default_factory=list)  # empty means any
    sections: dict[str, str] = field(default_factory=dict)  # slug -> body text

    def covers(self, namespace: str) -> bool:
        return not self.namespaces or not namespace or namespace in self.namespaces

    def section_lines(self, section: str) -> list[str]:
        """Bullet / numbered lines of a section, markers stripped."""
        lines = []
        for raw in self.sections.get(section, "").splitlines():
            m = re.match(r"^\s*(?:\d+\.|[-*])\s+(.*\S)\s*$", raw)
            if m:
                lines.append(m.group(1))
        return lines

    def severity_for(self, metrics: dict[str, float]) -> Optional[str]:
        """Evaluate the runbook's severity rules. None if no rule could be evaluated."""
        rules = self.severity.get("rules", [])
        evaluable = False
        for rule in rules:
            conds = rule.get("all", [])
            if all(c["metric"] in metrics for c in conds):
                evaluable = True
                if all(_OPS[c["op"]](metrics[c["metric"]], c["value"]) for c in conds):
                    return rule["severity"]
        return self.severity.get("default") if evaluable else None


def load_runbooks(directory: Optional[Path] = None) -> dict[str, Runbook]:
    directory = Path(directory) if directory else DEFAULT_DIR
    books: dict[str, Runbook] = {}
    for path in sorted(directory.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        _, front, body = raw.split("---", 2)
        meta = yaml.safe_load(front)
        sections: dict[str, str] = {}
        current = None
        for line in body.splitlines():
            if line.startswith("## "):
                current = slug(line[3:])
                sections[current] = ""
            elif current:
                sections[current] += line + "\n"
        books[meta["id"]] = Runbook(
            id=meta["id"],
            title=meta["title"],
            service=meta.get("service", ""),
            severity=meta.get("severity", {}),
            namespaces=meta.get("namespaces", []),
            sections={k: v.strip() for k, v in sections.items()},
        )
    return books
