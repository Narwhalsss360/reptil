from typing import Annotated, Any, cast
from weakref import WeakKeyDictionary

import npycli
from npycli import CLI, AnnotationPreview, Command, CommandArgumentError, Description
from npycli.command import is_sync_cmd
from npycli.parameters import BypassParse

CLI_TO_ENV: WeakKeyDictionary[CLI, dict[str, Any]] = WeakKeyDictionary()


def add_sub_cli(from_: CLI, to: CLI) -> None:
    CLI_TO_ENV.setdefault(from_, {})
    if "sub_clis" not in CLI_TO_ENV[from_]:
        CLI_TO_ENV[from_]["sub_clis"] = [to]
        return

    sub_clis_unsafe: Any = CLI_TO_ENV[from_]["sub_clis"]
    assert isinstance(sub_clis_unsafe, list)
    assert all(isinstance(x, CLI) for x in sub_clis_unsafe)  # pyright: ignore[reportUnknownVariableType]
    sub_clis = cast(list[CLI], sub_clis_unsafe)
    sub_clis.append(to)


def get_sub_clis(cli: CLI) -> list[CLI]:
    CLI_TO_ENV.setdefault(cli, {})
    if "sub_clis" not in CLI_TO_ENV[cli]:
        return []

    sub_clis_unsafe: Any = CLI_TO_ENV[cli]["sub_clis"]
    assert isinstance(sub_clis_unsafe, list)
    assert all(isinstance(sub, CLI) for sub in sub_clis_unsafe)  # pyright: ignore[reportUnknownVariableType]
    return cast(list[CLI], sub_clis_unsafe)


def get_sub_cli(cli: CLI, title: str) -> CLI | None:
    return next(filter(lambda cli: cli.title == title, get_sub_clis(cli)), None)


def make_cli_coalesce_command(
    from_: CLI, to: CLI, names: tuple[str] | None = None
) -> Command:
    help_cmd: npycli.abc.Command | None = to.get_command("help")

    add_sub_cli(from_, to)

    def coalesce_with_help(
        *subcommand: Annotated[
            BypassParse,
            AnnotationPreview("..."),
            Description(
                f"CLI for {to.title}. Try '{to.title} help' or '{to.title} --help'"
            ),
        ],
        help: bool = False,
    ) -> Any:
        assert help_cmd is not None
        assert is_sync_cmd(help_cmd)

        if help:
            if (
                len(subcommand) > 0
                and (sub_cli := get_sub_cli(from_, subcommand[0])) is not None
            ):
                return to.exec([sub_cli.title, help_cmd.name, *subcommand[1:]])

            try:
                return to.exec([help_cmd.name, *subcommand])
            except CommandArgumentError:
                return to.exec([help_cmd.name])

        return to.exec(list(subcommand))

    def coalesce(*subcommand: Annotated[BypassParse, AnnotationPreview("...")]) -> Any:
        return to.exec(list(subcommand))

    names = names or (to.title,)
    return Command.create(
        coalesce if help_cmd is None else coalesce_with_help,
        names=names,
        help=f"Invoke the sub-cli {to.title}. For more information, use {names[0]} help.",
    ).with_default_parser(from_.parser)
