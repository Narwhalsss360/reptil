from .__main__ import main
from shlex import split


def reptil(args_or_line: list[str] | str) -> int:
    args_or_line = args_or_line if isinstance(args_or_line, list) else split(args_or_line)
    return main(args_or_line)
