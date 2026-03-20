from typing import Annotated, Any
from npycli.parameters import BypassParse
from npycli import (
    CLI,
    AnnotationPreview,
    Command,
    Description
)


def make_cli_coalesce_command(from_: CLI, to: CLI, names: tuple[str] | None = None) -> Command:
    assert from_.kwarg_prefix == to.kwarg_prefix
    has_help: bool = to.get_command("help") is not None

    def coalesce(
        *subcommand: Annotated[
            BypassParse,
            AnnotationPreview("..."),
            Description(f"CLI for {to.title}.{(f" Try {to.title} help" if has_help else "")}")
        ]
    ) -> Any:
        return to.exec(list(subcommand))

    names = names or (to.title,)
    return Command.create(
        coalesce,
        names=names,
        help=f"Invoke the sub-cli {to.title}. For more information, use {names[0]} help.",
        kwarg_prefix=to.kwarg_prefix
    )
