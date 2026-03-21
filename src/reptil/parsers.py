from typing import Callable, Any

from npycli import ParsingError
from npycli.parameters import CommandParameterType


TRUTHY: tuple[str, ...] = "y", "yes", "t", "true", "on", "enable", "enabled", "1", "continue"
FALSY: tuple[str, ...] = "n", "no", "f", "false", "off", "disable", "disable", "0", "cancel"


def bool_parser(s: str) -> bool:
    s = s.strip().lower()
    if s in TRUTHY:
        return True
    if s in FALSY:
        return False
    raise ParsingError(s, f"{s} was neither {repr(TRUTHY)} or {repr(FALSY)}")


parsers: dict[CommandParameterType, Callable[[str], Any]] = {
    bool: bool_parser
}
