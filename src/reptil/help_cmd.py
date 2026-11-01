from __future__ import annotations

from dataclasses import fields
from inspect import getmembers
from typing import TYPE_CHECKING, Annotated, Any, Optional

from npycli import CLI, Alias
from npycli.command import Command
from npycli.kwarg_aliasing import alias_kwargs
from npycli.parameters import CommandParameter

from reptil.config import TAB_STRING

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


def get_properties(obj: Any) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for name, member in getmembers(obj.__class__):
        if not isinstance(member, property):
            continue
        try:
            properties[name] = getattr(obj, name)
        except AttributeError:
            continue

    return properties


def get_fields_and_properties(obj: DataclassInstance) -> dict[str, Any]:
    return {
        **{field.name: getattr(obj, field.name, None) for field in fields(obj)},
        **get_properties(obj),
    }


def cmd_basic_help_with_help_text(cmd: Command) -> str:
    if cmd.help is None:
        return cmd.basic_command_help()

    return f"{cmd.basic_command_help()}\n{TAB_STRING}{cmd.help.replace('\n', f'\n{TAB_STRING}')}"


def parameter_basic_help_with_description(parameter: CommandParameter) -> str:
    if not parameter.description:
        return parameter.basic_parameter_help()

    return f"{parameter.basic_parameter_help()}\n{TAB_STRING}{parameter.description.replace('\n', f'\n{TAB_STRING}')}"


def make_help_cmd(cli: CLI, cli_description: str) -> Command:
    @alias_kwargs(
        {"command_name": ("command-name",), "parameter_name": ("parameter-name",)}
    )
    def help_cmd(
        command_name: Annotated[str | None, Alias("command-name", private=True)] = None,
        parameter_name: Annotated[
            str | None, Alias("parameter-name", private=True)
        ] = None,
        extended: bool = False,
        properties: bool = False,
    ) -> str:
        if extended and properties:
            raise NotImplementedError()

        if extended:
            command_help, parameter_help = (
                Command.extended_command_help,
                CommandParameter.extended_parameter_help,
            )
        else:
            command_help, parameter_help = (
                cmd_basic_help_with_help_text,
                parameter_basic_help_with_description,
            )

        if command_name is None:
            if properties:
                raise NotImplementedError()

            return "\n\n".join(
                [cli_description, *[command_help(cmd) for cmd in cli.commands]]
            )

        if (command := cli.get_command(command_name)) is None:
            return f"{command_name} is not a command."

        if parameter_name is not None:
            if (
                parameter := next(
                    filter(lambda p: parameter_name in p.names, command.parameters),
                    None,
                )
            ) is None:
                return f"'{parameter_name}' is not a parameter"
            if properties:
                return "\n".join(
                    [
                        f"{prop}: {val}"
                        for prop, val in get_fields_and_properties(parameter).items()
                    ]
                )
            return parameter_help(parameter)

        if properties:
            return "\n".join(
                [
                    f"{prop}: {val}"
                    for prop, val in get_fields_and_properties(command).items()
                ]
            )
        return command_help(command)

    return Command.create(
        help_cmd,
        names=("help", "h"),
        help=(
            "<     >: Positional or keyword argument\n"
            "<*    >: Variable positional\n"
            "<**   >: Variable keyword\n"
            "/      : Positional-keyword only delimiter\n"
            "<:    >: Parameter type\n"
            "<: =  >: Default value\n"
            "[     ]: Boolean flag (keyword only, no value needed)\n"
            f"Keyword prefix: {cli.kwarg_prefix}"
        ),
        kwarg_prefix=cli.kwarg_prefix,
    )
