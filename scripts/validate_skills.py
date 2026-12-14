#!/usr/bin/env python3
"""Check every skill folder: frontmatter, names, links, and the shared helper copies. Stdlib only.

Exit code 0 when all skills pass, 1 otherwise. Run from anywhere:
  python3 scripts/validate_skills.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
SHARED = ROOT / "shared" / "ergoscan_api.py"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
ALLOWED_KEYS = {"name", "description", "license", "metadata", "compatibility", "allowed-tools"}


def frontmatter(text: str) -> dict[str, object]:
    """The small YAML subset SKILL.md uses: scalars, folded `>-` blocks, one level of mapping."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("must start with a --- frontmatter line")
    try:
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        raise ValueError("frontmatter has no closing ---") from None
    data: dict[str, object] = {}
    key = None
    mode = None
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        if raw.startswith(" ") and key:
            if mode == "folded":
                data[key] = (str(data[key]) + " " + raw.strip()).strip()
            elif mode == "map":
                k, _, v = raw.strip().partition(":")
                assert isinstance(data[key], dict)
                data[key][k.strip()] = v.strip()
            continue
        k, sep, v = raw.partition(":")
        if not sep:
            raise ValueError(f"cannot read frontmatter line: {raw!r}")
        key, v = k.strip(), v.strip()
        if v in (">-", ">", "|", "|-"):
            data[key], mode = "", "folded"
        elif v == "":
            data[key], mode = {}, "map"
        else:
            data[key], mode = v.strip("'\""), None
    return data


def check_skill(folder: Path) -> list[str]:
    problems = []
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return [f"{folder.name}: SKILL.md is missing"]
    text = skill.read_text(encoding="utf-8")
    try:
        meta = frontmatter(text)
    except ValueError as error:
        return [f"{folder.name}: {error}"]
    name = meta.get("name")
    if name != folder.name:
        problems.append(f"{folder.name}: name {name!r} must equal the folder name")
    if not isinstance(name, str) or not NAME.match(name) or len(name) > 64:
        problems.append(f"{folder.name}: name must be lowercase words joined by hyphens, at most 64 characters")
    description = meta.get("description")
    if not isinstance(description, str) or not description:
        problems.append(f"{folder.name}: description is missing")
    elif len(description) > 1024:
        problems.append(f"{folder.name}: description is {len(description)} characters, limit 1024")
    unknown = set(meta) - ALLOWED_KEYS
    if unknown:
        problems.append(f"{folder.name}: unknown frontmatter keys {sorted(unknown)}")
    for md in [skill, *sorted(folder.glob("references/*.md"))]:
        for target in LINK.findall(md.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not (md.parent / target).resolve().exists():
                problems.append(f"{folder.name}: broken link {target} in {md.relative_to(folder)}")
    problems += check_agents_yaml(folder)
    helper = folder / "scripts" / "ergoscan_api.py"
    if helper.exists() and helper.read_bytes() != SHARED.read_bytes():
        problems.append(f"{folder.name}: scripts/ergoscan_api.py differs from shared/ (run scripts/sync_shared.py)")
    return problems


def check_agents_yaml(folder: Path) -> list[str]:
    """agents/openai.yaml: interface with three quoted strings; the prompt names this skill."""
    path = folder / "agents" / "openai.yaml"
    if not path.exists():
        return []
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines or lines[0].strip() != "interface:":
        return [f"{folder.name}: agents/openai.yaml must start with 'interface:'"]
    values = {}
    for line in lines[1:]:
        key, sep, value = line.strip().partition(":")
        value = value.strip()
        if not line.startswith("  ") or not sep or not (value.startswith('"') and value.endswith('"')):
            return [f"{folder.name}: agents/openai.yaml line is not '  key: \"text\"': {line.strip()!r}"]
        values[key] = value[1:-1]
    problems = []
    for key in ("display_name", "short_description", "default_prompt"):
        if not values.get(key):
            problems.append(f"{folder.name}: agents/openai.yaml has no {key}")
    prompt = values.get("default_prompt", "")
    if prompt and not prompt.startswith(f"Use ${folder.name} "):
        problems.append(f"{folder.name}: agents/openai.yaml default_prompt must start with 'Use ${folder.name} '")
    return problems


def main() -> int:
    folders = sorted(p for p in SKILLS.iterdir() if p.is_dir())
    problems = [p for folder in folders for p in check_skill(folder)]
    for p in problems:
        print("FAIL", p)
    print(f"{len(folders)} skills checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
