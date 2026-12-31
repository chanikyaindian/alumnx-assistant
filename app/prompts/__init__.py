"""Reviewed system instructions, loaded from the application package only."""

from pathlib import Path

_ROOT = Path(__file__).parent
PDF = (_ROOT / "pdf.v3.txt").read_text(encoding="utf8").strip()
EVIDENCE = (_ROOT / "evidence.v1.txt").read_text(encoding="utf8").strip()
SKILLS = (_ROOT / "skills.v1.txt").read_text(encoding="utf8").strip()
