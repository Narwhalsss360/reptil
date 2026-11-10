from asyncio import run
from inspect import iscoroutine
from sys import stderr
from traceback import format_exception
from typing import Any, cast

import npycli
from npycli import (
    CLI,
    Command,
    CommandArgumentError,
    CommandParameter,
    EmptyEntriesError,
)
from npycli.ansi.const.sgr import (
    BOLD_OR_INCREASED_INTENSITY,
    DEFAULT_RENDITION,
    RED_DISPLAY,
    SLOWLY_BLINKING,
)
from npycli.ansi.sequence_types import ControlSequence
from npycli.ansi.sequences import SGR
from npycli.command import is_sync_cmd
from npycli.errors import causes

from reptil.config import TAB_STRING

from .dbg import debugging_mode

ERROR_FATAL_RENDITION: ControlSequence = SGR(
    RED_DISPLAY, SLOWLY_BLINKING, BOLD_OR_INCREASED_INTENSITY
)
RESET_RENDITION: ControlSequence = SGR(DEFAULT_RENDITION)


def retvals_handler(
    cli: npycli.abc.CLI, command: npycli.abc.Command, retval: Any
) -> Any:
    cast(None, cli)
    cast(None, command)

    if iscoroutine(retval):
        retval = run(retval, debug=debugging_mode())
    return retval


def get_trivial_help_cmd(cli: CLI) -> Command | None:
    if (help_cmd := cli.get_command("help")) is None:
        return None

    assert is_sync_cmd(help_cmd)
    if not help_cmd.parameters:
        return help_cmd

    if help_cmd.parameters[0].default != CommandParameter.empty:
        return help_cmd

    return None


def errors_handler(
    cli: npycli.abc.CLI, command: npycli.abc.Command, exception: Exception
) -> Any:
    assert isinstance(cli, CLI)

    code: int = 1
    if isinstance(exception, EmptyEntriesError):
        if help_cmd := get_trivial_help_cmd(cli):
            print(help_cmd.sync_exec_with(()))
        code = 0
        return code

    if debugging_mode():
        for i, cause in enumerate(causes(exception, True)):
            if i == 0:
                print("\n".join(format_exception(exception)), file=stderr)
                continue
            print("\n".join([f"  {line}" for line in format_exception(exception)]))
        print("\n")

    causes_strings: list[str] = []
    for i, cause in enumerate(causes(exception, True)):
        if isinstance(cause, CommandArgumentError):
            code = 2
        causes_strings.append(
            f"{ERROR_FATAL_RENDITION}"
            f"{TAB_STRING if i != 0 else ''}{cause.__class__.__name__}:"
            f"{RESET_RENDITION}"
            f" {cause}"
        )

    error_string: str = "\n".join(causes_strings)
    print(
        ERROR_FATAL_RENDITION,
        f"Error executing {cli.title}:{command.name},\n",
        RESET_RENDITION,
        error_string,
        sep="",
        file=stderr,
    )
    return code
