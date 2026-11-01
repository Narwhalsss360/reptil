from io import StringIO
from os import get_terminal_size
from sys import stderr, stdout
from typing import Any, TextIO

from npycli.ansi.parsing import strip_control_sequences
from npycli.ansi.sequence_types import ControlSequence
from npycli.ansi.sequences import CUU, IL


class InPlacePrint:
    def __init__(self, file: TextIO) -> None:
        self.last_lines: list[str] | None = None
        self._file: TextIO = file

    @staticmethod
    def wrap(string: str, columns: int) -> list[str]:
        lines: list[str] = string.split("\n")
        i: int = 0
        while i < len(lines):
            if len(strip_control_sequences(lines[i])) > columns:
                this, next = lines[i][:columns], lines[i][columns:]
                lines[i] = this
                lines.insert(i + 1, next)
            i += 1
        return lines

    @staticmethod
    def pad(lines: list[str], padding: list[int]) -> list[str]:
        if len(lines) != len(padding):
            raise ValueError("'lines' and 'padding' must be the same size.")

        padded: list[str] = lines.copy()
        for i, (padded_line, pad) in enumerate(zip(padded, padding)):
            stripped_len: int = len(strip_control_sequences(padded_line))
            if stripped_len < pad:
                padded[i] = f"{padded[i]}{' ' * (pad - stripped_len)}"

        return padded

    def print(self, *values: Any, sep: str = " ", end: str = "\n") -> bool:
        buffer: StringIO = StringIO()
        print(*values, sep=sep, end=end, file=buffer, flush=True)
        terminal_size = get_terminal_size(self._file.fileno())
        lines: list[str] = InPlacePrint.wrap(buffer.getvalue(), terminal_size.columns)
        with_clearing: list[str] = lines.copy()

        if self.last_lines is not None:
            if len(self.last_lines) > len(lines):
                clearing_line: str = " " * terminal_size.columns
                with_clearing.extend(
                    clearing_line for _ in range(len(self.last_lines) - len(lines))
                )

            padding: list[int] = [
                len(strip_control_sequences(last_line)) for last_line in self.last_lines
            ]
            if len(padding) < len(with_clearing):
                padding.extend(0 for _ in range(len(lines) - len(padding)))
            with_clearing = InPlacePrint.pad(with_clearing, padding)

        self.last_lines = lines
        print("\n".join(with_clearing), file=self._file)
        if len(with_clearing) >= terminal_size.lines:
            self.last_lines = None
            if len(with_clearing) > len(lines):
                CUU(len(with_clearing) - len(lines), file=self._file)
            return False

        CUU(len(with_clearing), file=self._file)
        return True

    def print_above(self, *values: Any, sep: str = " ", end: str = "") -> None:
        buffer: StringIO = StringIO()
        print(*values, sep=sep, end=end, file=buffer, flush=True)
        terminal_size = get_terminal_size(self._file.fileno())
        lines: list[str] = InPlacePrint.wrap(buffer.getvalue(), terminal_size.columns)

        if not self.last_lines:
            print("\n".join(lines), file=self._file)
            return

        IL(len(lines), file=self._file)
        print("\n".join(lines), file=self._file)

    def clear(self) -> bool:
        if self.last_lines is None:
            return True
        terminal_size = get_terminal_size(self._file.fileno())
        if len(self.last_lines) >= terminal_size.lines:
            self.last_lines = None
            return False

        clearing_line: str = " " * terminal_size.columns
        print(
            "\n".join([clearing_line for _ in range(len(self.last_lines))]),
            file=self._file,
        )
        CUU(len(self.last_lines), file=self._file)
        return True

    def done(self) -> bool:
        if self.last_lines is None:
            return True
        terminal_size = get_terminal_size(self._file.fileno())
        if len(self.last_lines) >= terminal_size.lines:
            self.last_lines = None
            return False

        print("\n" * len(self.last_lines), end="", file=self._file)
        return True

    def __call__(self, *values: Any, sep: str = " ", end: str = "\n") -> bool:
        return self.print(*values, sep=sep, end=end)


def status_tty() -> TextIO | None:
    if stdout.isatty():
        try:
            get_terminal_size(stdout.fileno())
            return stdout
        except OSError:
            pass

    if stderr.isatty():
        try:
            get_terminal_size(stderr.fileno())
            return stderr
        except OSError:
            pass

    return None


class TaskStatusPrinter:
    def __init__(self) -> None:
        self.in_place_print: InPlacePrint | None = None
        self.status_file: TextIO
        self.error_file: TextIO
        self.final_file: TextIO

        if status_file := status_tty():
            self.in_place_print = InPlacePrint(status_file)
            self.status_file = status_file
            self.error_file = stderr
            self.final_file = stderr
        else:
            self.status_file = stderr
            self.error_file = stderr
            self.final_file = stderr

    def ansi_guard(self, ansi: ControlSequence) -> str:
        if self.in_place_print:
            return str(ansi)
        return ""

    def status_print(
        self, *values: Any, sep: str = " ", end: str | None = None
    ) -> bool:
        if self.in_place_print:
            return self.in_place_print.print(
                *values, sep=sep, end="" if end is None else end
            )
        print(*values, sep=sep, end=end, file=self.status_file)
        return True

    def error_print(self, *values: Any, sep: str = " ", end: str | None = None) -> None:
        if self.in_place_print:
            self.in_place_print.print_above(
                *values, sep=sep, end="" if end is None else end
            )
            return
        print(*values, sep=sep, end=end, file=self.error_file)

    def final_print(self, *values: Any, sep: str = " ", end: str | None = None) -> None:
        if self.in_place_print:
            self.in_place_print.print_above(
                *values, sep=sep, end="" if end is None else end
            )
            return
        print(*values, sep=sep, end=end, file=self.final_file)

    def status_done(self) -> bool:
        if self.in_place_print is None:
            return True
        return self.in_place_print.done()

    def status_clear(self) -> bool:
        if self.in_place_print is None:
            return True
        return self.in_place_print.clear()
