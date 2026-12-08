"""Package every portable skill in skills/ as an uploadable zip (and .skill) archive.

Usage: python scripts/package_skills.py [--out dist/skills]

Each archive contains a single top-level folder named after the skill, which is the
layout Claude.ai / Claude Desktop skill upload and other Agent Skills hosts expect.
"""

from __future__ import annotations

import argparse
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
EXCLUDE_SUFFIXES = {".pyc"}


def package(skill_dir: Path, out_dir: Path) -> Path:
    archive = out_dir / f"{skill_dir.name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(skill_dir.rglob("*")):
            rel = path.relative_to(skill_dir)
            if path.is_dir() or EXCLUDE_DIRS.intersection(rel.parts) or path.suffix in EXCLUDE_SUFFIXES:
                continue
            zf.write(path, Path(skill_dir.name) / rel)
    shutil.copyfile(archive, archive.with_suffix(".skill"))
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist" / "skills"))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for skill_dir in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists()):
        print(package(skill_dir, out_dir))


if __name__ == "__main__":
    main()
