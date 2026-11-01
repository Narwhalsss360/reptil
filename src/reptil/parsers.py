from collections.abc import Callable
from typing import Any

from npycli import ParsingError
from npycli.parameters import CommandParameterType

TRUTHY: tuple[str, ...] = (
    "y",
    "yes",
    "t",
    "true",
    "on",
    "enable",
    "enabled",
    "1",
    "continue",
)
FALSY: tuple[str, ...] = (
    "n",
    "no",
    "f",
    "false",
    "off",
    "disable",
    "disable",
    "0",
    "cancel",
)


def bool_parser(s: str) -> bool:
    s = s.strip().lower()
    if s in TRUTHY:
        return True
    if s in FALSY:
        return False
    raise ParsingError(s, f"{s} was neither {TRUTHY!r} or {FALSY!r}")


type KVP[ValueType] = tuple[str, ValueType]


def create_kvp_parser[ValueType](
    value_type: type[ValueType],
    delimiter: str = "=",
    value_parser: Callable[[str], ValueType] | None = None,
) -> Callable[[str], tuple[str, ValueType]]:
    assert delimiter, "Must be a non-empty string."

    def default_parser(s: str) -> ValueType:
        try:
            return value_type(s)  # pyright: ignore [reportCallIssue]
        except Exception as e:
            raise ParsingError(
                s, f"default_parser for {value_type.__name__} failed."
            ) from e

    value_parser = value_parser or default_parser

    def parser(arg: str) -> tuple[str, ValueType]:
        if delimiter not in arg:
            raise ParsingError(arg, f"Argument does not have delimiter {delimiter!r}.")
        index = arg.index(delimiter)
        return arg[:index], value_parser(arg[index + len(delimiter) :])

    return parser


parsers: dict[CommandParameterType, Callable[[str], Any]] = {bool: bool_parser}
