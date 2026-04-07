from glob import glob
from pathlib import Path
from reptil.ignore import template
from asyncio import run


def visual_studio() -> str | None:
	if glob("*.sln") or glob("*.slnx"):
		return "VisualStudio.gitignore"
	return None


def visual_studio_code() -> str | None:
	if glob(".vscode"):
		return "VisualStudioCode.gitignore"
	return None


def python_ignore() -> str | None:
	if Path("pyproject.toml").exists() or Path("setup.py").exists() or Path(".venv").exists():
		return "Python.gitignore"
	return None


ignores: list[str] = [
	ignore
	for ignore in (
		visual_studio(),
		visual_studio_code(),
		python_ignore()
	)
	if ignore is not None
]


if __name__ == "__main__":
	if ignores:
		run(template(*ignores))
