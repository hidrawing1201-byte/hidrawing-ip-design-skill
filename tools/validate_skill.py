#!/usr/bin/env python3
"""Validate this portable skill without calling models or executing its workflow."""
from __future__ import annotations
import ast
from pathlib import Path
import re
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/"skills/hidrawing-ip-design"

def validate() -> list[str]:
    errors = []
    text = (SKILL/"SKILL.md").read_text(encoding="utf-8-sig")
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not match:
        return ["SKILL.md needs YAML frontmatter."]
    front = yaml.safe_load(match.group(1))
    if front.get("name") != SKILL.name or not str(front.get("description", "")).strip():
        errors.append("Skill name/description is missing or inconsistent.")
    if not re.fullmatch(r"[a-z0-9-]{1,64}", front.get("name", "")):
        errors.append("Skill name is not portable.")
    metadata = yaml.safe_load((SKILL/"agents/openai.yaml").read_text(encoding="utf-8-sig"))
    if "$hidrawing-ip-design" not in metadata.get("interface", {}).get("default_prompt", ""):
        errors.append("UI prompt must explicitly invoke the skill.")
    for path in SKILL.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix in {".md", ".yaml", ".py", ".json", ".txt", ".svg"}:
            try:
                body = path.read_text(encoding="utf-8-sig")
            except UnicodeError:
                errors.append(f"Not UTF-8: {path.relative_to(ROOT)}")
                continue
            if re.search(r"(?<![A-Za-z0-9])[A-Za-z]:[/\\]|/(?:Users|home)/[^/\s]+/|\.codex[/\\]generated_images", body):
                errors.append(f"Private workstation dependency: {path.relative_to(ROOT)}")
            if path.suffix == ".py":
                try:
                    ast.parse(body, filename=path.name)
                except SyntaxError as error:
                    errors.append(f"Invalid Python {path.name}: {error}")
            if path.suffix == ".md":
                for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", body):
                    if re.match(r"(?:https?://|#)", target):
                        continue
                    local = (path.parent/target.split("#")[0]).resolve()
                    if not local.is_relative_to(SKILL.resolve()) or not local.exists():
                        errors.append(f"Broken or escaping skill reference in {path.name}: {target}")
    for script in ["project.py", "render_lettering.py", "render_board.py", "build_delivery.py", "doctor.py", "setup_env.py"]:
        if not (SKILL/"scripts"/script).is_file():
            errors.append(f"Missing helper {script}")
    if re.search(r"\bTODO\b|\[TODO", text):
        errors.append("Unfinished skill scaffold.")
    if not (SKILL/"requirements.txt").is_file() or not (SKILL/"LICENSE").is_file():
        errors.append("Installed skill needs requirements and license.")
    return errors

if __name__ == "__main__":
    problems = validate()
    for problem in problems:
        print(problem)
    print("PASS: portable skill structure" if not problems else f"FAIL: {len(problems)} issue(s)")
    raise SystemExit(bool(problems))
