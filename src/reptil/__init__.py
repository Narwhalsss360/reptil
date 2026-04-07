from .__main__ import main_cmd, main_cli, main
from shlex import split


def reptil(args_or_line: list[str] | str) -> int:
    args_or_line = args_or_line if isinstance(args_or_line, list) else split(args_or_line)
    return main_cmd.exec_with(args_or_line, main_cli.parsers)


__all__ = [
    "main_cmd",
    "main_cli",
    "main",
    "reptil"
]

