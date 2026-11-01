from collections.abc import Callable
from typing import Any

from npycli import ParsingError

type Number = float | int


def constrain_number_hook(
    for_types: tuple[type],
    low: Number,
    high: Number,
    include_low: bool = True,
    include_high: bool = True,
    exception_message: str | None = None,
) -> Callable[[Number], Number]:
    def hook(number: Number) -> Any:
        if not isinstance(number, for_types):
            return number
        if low < number < high:
            return number
        if include_low and number == low:
            return number
        if include_high and number == high:
            return number

        if exception_message:
            raise ParsingError(exception_message)

        if number <= low:
            return low
        return high

    return hook
