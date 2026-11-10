from typing import Annotated, Any, cast

import npycli
from npycli import CLI, AnnotationPreview, Command, CommandArgumentError, Description
from npycli.command import is_sync_cmd
from npycli.parameters import BypassParse


def add_sub_cli(from_: CLI, to: CLI) -> None:
    if "sub_clis" not in from_.env:
        from_.env["sub_clis"] = [to]
        return

    sub_clis_unsafe: Any = from_.env["sub_clis"]
    assert isinstance(sub_clis_unsafe, list)
    assert all(isinstance(x, CLI) for x in sub_clis_unsafe)  # pyright: ignore[reportUnknownVariableType]
    sub_clis = cast(list[CLI], sub_clis_unsafe)
    sub_clis.append(to)


def get_sub_clis(cli: CLI) -> list[CLI]:
    if "sub_clis" not in cli.env:
        return []

    sub_clis_unsafe: Any = cli.env["sub_clis"]
    assert isinstance(sub_clis_unsafe, list)
    assert all(isinstance(sub, CLI) for sub in sub_clis_unsafe)  # pyright: ignore[reportUnknownVariableType]
    return cast(list[CLI], sub_clis_unsafe)


def get_sub_cli(cli: CLI, title: str) -> CLI | None:
    return next(filter(lambda cli: cli.title == title, get_sub_clis(cli)), None)


def make_cli_coalesce_command(
    from_: CLI, to: CLI, names: tuple[str] | None = None
) -> Command:
    assert from_.kwarg_prefix == to.kwarg_prefix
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
        kwarg_prefix=to.kwarg_prefix,
    )
