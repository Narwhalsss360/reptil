from asyncio import CancelledError
from typing import Annotated, Any
from sys import argv, stderr
from npycli import (
    CLI,
    Alias,
    CLIError,
    Command,
    Description
)
from pathlib import Path
from npycli.kwarg_aliasing import alias_kwargs
from npycli.parameters import BypassParse
from .config import CONFIG_PATH, TAB_STRING, ReptilConfig, current_config
from .help_cmd import make_help_cmd
from .handlers import retvals_handler, errors_handler
from .cli_coalesce import make_cli_coalesce_command
from .parsers import bool_parser, parsers
from .ignorer import ignorer_cli


if argv:
    if Path(argv[0]).name.endswith(".py"):
        NAME = "reptil"
    else:
        NAME = Path(argv[0]).name
else:
    NAME = "reptil"

main_cli: CLI = CLI(NAME, parsers=parsers)
sub_clis: tuple[CLI, ...] = ignorer_cli,
description: str = (
    f"{main_cli.title} CLI.\n"
    f"Configuration: {CONFIG_PATH}\n"
    f"Sub-CLIS:\n{"\n".join([f"{TAB_STRING}{cli.title}" for cli in sub_clis])}\n"
    f"Invoke a command by specifying it's name, ex. {main_cli.title} help"
)
help_cmd: Command = make_help_cmd(main_cli, description)
main_cli.add_command(help_cmd)
for sub_cli in sub_clis:
    main_cli.add_command(make_cli_coalesce_command(main_cli, sub_cli))


@main_cli.retvals()
def retvals(command: Command, retval: Any) -> Any:
    retval = retvals_handler(main_cli, command, retval)
    if retval is not None:
        print(retval)
    return retval


@main_cli.errors()
def errors(command: Command, exception: Exception) -> Any:
    cli: CLI = exception.cli if isinstance(exception, CLIError) and exception.cli else main_cli
    command = exception.command if isinstance(exception, CLIError) and exception.command else command
    if exception.__class__ is CLIError and isinstance(exception.__cause__, Exception):
        exception = exception.__cause__

    return errors_handler(cli, command, exception)


@main_cli.cmd("make-config", help="Make the default configuration and output to stdout (default) or to file")
@alias_kwargs({"write_file": ("write-file",)})
def make_config(
    write_file: Annotated[bool, Description("Write to file instead of srdout"), Alias("write-file", private=True)] = False
) -> str | None:
    if write_file:
        if CONFIG_PATH.exists():
            if not bool_parser(input("Are you sure you want to overwrite the current configuration (y/n)? ")):
                raise CancelledError()
        with open(CONFIG_PATH, "w") as file:
            file.write(ReptilConfig().to_json())
            return None

    return ReptilConfig().to_json()


@main_cli.cmd("dump-config", help="Dump the current config to stdout")
def dump_config() -> str:
    return current_config().to_json()


@main_cli.cmd()
def echo(*entries: BypassParse) -> str:
    return repr(entries)


def main(args: list[str]) -> int:
    try:
        retval: Any = main_cli.exec(args)
    except CLIError as err:
        retval = errors_handler(main_cli, Command(lambda: None, (main_cli.title,)), err)
    except (KeyboardInterrupt, CancelledError) as err:
        print("Operation cancelled by user.", file=stderr)
        retval = 1 if isinstance(err, CancelledError) else 0

    if isinstance(retval, int):
        return retval
    return 0


def entry() -> None:
    exit(main(argv[1:]))


if __name__ == "__main__":
    entry()
