from asyncio import CancelledError
from pathlib import Path
from sys import argv, exit, stderr
from typing import Annotated, Any

import npycli
from npycli import (
    CLI,
    Alias,
    AnnotationPreview,
    CLIError,
    Command,
    CommandArgumentError,
    DefaultPreview,
    Description,
)
from npycli.command import is_sync_cmd
from npycli.parameters import BypassParse

from reptil.dbg import set_debug

from .cli_coalesce import get_sub_cli, make_cli_coalesce_command
from .config import (
    CONFIG_PATH,
    TAB_STRING,
    ReptilConfig,
    commit,
    current_config,
    set_config,
)
from .handlers import errors_handler, retvals_handler
from .help_cmd import make_help_cmd
from .ignore import ignore_cli
from .license import license_cli
from .parsers import bool_parser, parsers

if argv:
    if Path(argv[0]).name.endswith(".py"):
        title = "reptil"
    else:
        title = Path(argv[0]).name
else:
    title = "reptil"

main_cli: CLI = CLI(title, parsers=parsers)


@main_cli.retvals()
def retvals(command: npycli.abc.Command, retval: Any) -> Any:
    assert is_sync_cmd(command)
    retval = retvals_handler(main_cli, command, retval)
    if retval is not None:
        print(retval)
    return retval


@main_cli.errors()
def errors(command: npycli.abc.Command, exception: Exception) -> Any:
    assert is_sync_cmd(command)
    cli: npycli.abc.CLI = (
        exception.cli if isinstance(exception, CLIError) and exception.cli else main_cli
    )
    command = (
        exception.command
        if isinstance(exception, CLIError) and exception.command
        else command
    )
    if exception.__class__ is CLIError and isinstance(exception.__cause__, Exception):
        exception = exception.__cause__

    return errors_handler(cli, command, exception)


@main_cli.cmd(
    "make-config",
    help="Make the default configuration and output to stdout (default) or to file",
)
def make_config(
    write_file: Annotated[
        bool,
        Description("Write to file instead of srdout"),
        Alias("write-file", private=True),
    ] = False,
) -> str | None:
    if write_file:
        if CONFIG_PATH.exists() and not bool_parser(
            input(
                "Are you sure you want to overwrite the current configuration (y/n)? "
            )
        ):
            raise CancelledError()
        commit(ReptilConfig())
        return None

    return ReptilConfig().to_json()


@main_cli.cmd("dump-config", help="Dump the current config to stdout")
def dump_config() -> str:
    return current_config().to_json()


help_cmd: Command


def main(
    *main_args: BypassParse,
    help: bool = False,
    config: Annotated[
        Path | None,
        Description("Specify a configuration path"),
        AnnotationPreview("Path"),
        DefaultPreview(str(CONFIG_PATH)),
    ] = None,
    debug: Annotated[bool, Description("Debug mode")] = False,
) -> int:
    try:
        args: list[str] = list(main_args)
        if debug:
            set_debug()

        if config is not None:
            set_config(config)

        if help:
            if (
                len(main_args) > 0
                and (sub_cli := get_sub_cli(main_cli, main_args[0])) is not None
            ):
                retval = main_cli.exec([sub_cli.title, help_cmd.name, *main_args[1:]])

            try:
                retval = main_cli.exec([help_cmd.name, *main_args])
            except CommandArgumentError:
                retval = main_cli.exec([help_cmd.name])

        else:
            retval: Any = main_cli.exec(args)
    except CLIError as err:
        retval = errors_handler(main_cli, Command(lambda: None, (),(main_cli.title,)), err)
    except (KeyboardInterrupt, CancelledError) as err:
        print("Operation cancelled by user.", file=stderr)
        retval = 1 if isinstance(err, CancelledError) else 0

    if isinstance(retval, int):
        return retval
    return 0


main_cmd: Command = Command.create(main, kwarg_prefix=main_cli.kwarg_prefix)
sub_clis: tuple[CLI, ...] = ignore_cli, license_cli
description: str = (
    f"{main_cli.title} CLI.\n"
    f"Sub-CLIS:\n{'\n'.join([f'{TAB_STRING}{cli.title}' for cli in sub_clis])}\n"
    f"Invoke a command by specifying it's name, ex. {main_cli.title} help\n"
    f"Global options and flags:\n"
    f"{main_cli.title} <*> {' '.join([parameter.basic_parameter_help() for parameter in main_cmd.parameters[1:]])} <**>"
)
help_cmd = make_help_cmd(main_cli, description)
main_cli.add_command(help_cmd)
for sub_cli in sub_clis:
    main_cli.add_command(make_cli_coalesce_command(main_cli, sub_cli))


def entry() -> None:
    try:
        exit(main_cmd.exec_with(argv[1:], main_cli.parsers))
    except CommandArgumentError as e:
        exit(errors_handler(main_cli, main_cmd, e))


if __name__ == "__main__":
    entry()
