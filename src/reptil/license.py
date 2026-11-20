import string
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import ParseResult, urlparse

from npycli import CLI, Description
from npycli.ansi.const.sgr import (
    BOLD_OR_INCREASED_INTENSITY,
    DEFAULT_RENDITION,
    GREEN_DISPLAY,
    RED_DISPLAY,
    SLOWLY_BLINKING,
)
from npycli.ansi.sequences import SGR
from npycli.errors import CommandArgumentError
from npycli.parameters import Alias, AnnotationPreview, DefaultPreview, ParseHooks

from .cli_coalesce import make_cli_coalesce_command
from .config import TAB_STRING, ReptilConfig, commit, current_config
from .console import TaskStatusPrinter
from .errors import ConfigurationError, UserError
from .help_cmd import make_help_cmd
from .parse_hooks import constrain_number_hook
from .parsers import KVP, PARSER, create_kvp_parser
from .resolver import (
    InvalidSourceError,
    NameNotFoundError,
    Resolver,
    ResolveStep,
    ResolvingState,
    SchemeHandler,
    create_file_handler,
)

license_cli: CLI = CLI("license", parser=PARSER)

sub_clis: tuple[CLI, ...] = ()
for sub_cli in sub_clis:
    license_cli.add_command(make_cli_coalesce_command(license_cli, sub_cli))

description: str = f"{license_cli.title} CLI." + (
    f" Sub-CLIS:\n{'\n'.join([f'{TAB_STRING}{cli.title}' for cli in sub_clis])}"
    if sub_clis
    else ""
)
license_cli.add_command(make_help_cmd(license_cli, description))

MAX_SOURCES: int = 2**32
CONSTRAIN_PRIORITY_POST_HOOK: Callable[[int], Any] = constrain_number_hook(
    (int,), 1, MAX_SOURCES, exception_message="Lowest priority is 1"
)
SOURCE_SPEC_PARAMETER_NAME = "source-spec"
SOURCE_SPEC_ANNOTATION_PREVIEW = "SourceSpec(source: str | by priority: int)"
type SourceSpec = int | str
type SourceSpecAnnotated = Annotated[
    SourceSpec,
    Alias(SOURCE_SPEC_PARAMETER_NAME, private=True),
    AnnotationPreview(SOURCE_SPEC_ANNOTATION_PREVIEW),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK),
]
type OptionalSourceSpecAnnotated = Annotated[
    SourceSpec | None,
    Alias(SOURCE_SPEC_PARAMETER_NAME, private=True),
    AnnotationPreview(SOURCE_SPEC_ANNOTATION_PREVIEW),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK),
]


type SourcePriority = int
type SourcePiorityAnnotated = Annotated[
    SourcePriority,
    AnnotationPreview("SourcePriority(int)"),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK),
]


type Substitution = KVP[str]
KVP_DELIMITER: str = "="


type Substitutions = Annotated[
    Substitution,
    AnnotationPreview(f"Key{KVP_DELIMITER}Value Pairs..."),
    Description(
        f"Specify the value of the argument as a key-value pair, ex. {license_cli.parser.keyword_prefix}substitution MyKey{KVP_DELIMITER}MyValue"
    ),
]


license_cli.parser.parsers[SourceSpec] = lambda s: int(s) if s.isdigit() else s
license_cli.parser.parsers[Substitution] = create_kvp_parser(str, KVP_DELIMITER)


scheme_handlers: dict[str, SchemeHandler] = {
    "file": create_file_handler(),
}


def source_error(source_str: str) -> InvalidSourceError | None:
    if source_str.count("{}") != 1:
        return InvalidSourceError(
            source_str, "All sources must have a {} format placeholder."
        )

    parsed: ParseResult = urlparse(source_str)
    if parsed.scheme not in scheme_handlers:
        return InvalidSourceError(source_str, "Unsupported scheme")

    return None


def get_source(
    config: ReptilConfig, source_spec: OptionalSourceSpecAnnotated, temporary: bool
) -> str:
    if isinstance(source_spec, int):
        if source_spec > len(config.license_sources):
            raise UserError(f"SourceSpec by priority {source_spec} was out of range")
        return config.license_sources[source_spec - 1]
    assert isinstance(source_spec, str)

    if source_spec not in config.license_sources and not temporary:
        raise UserError(f"SourceSpec {source_spec} does not exist")

    return source_spec


@license_cli.cmd(
    "source",
    help="license URI sources. Specify a string to add a source, or int to show source with specified priority. Must use {} where license template names should get placed",
)
def source_cmd(source_spec: OptionalSourceSpecAnnotated = None) -> str | None:
    config: ReptilConfig = current_config()
    if source_spec is None:
        return "\n".join(
            [f"{n}:{src}" for n, src in enumerate(config.license_sources, 1)]
        )

    if isinstance(source_spec, int):
        if source_spec > len(config.license_sources):
            raise CommandArgumentError(
                f"Source with priority {source_spec} does not exist."
            )
        return config.license_sources[source_spec - 1]

    if source_spec in config.license_sources:
        raise CommandArgumentError(
            f"The following source is already configured: {source_spec}"
        )

    if err := source_error(source_spec):
        raise err from CommandArgumentError("Invalid source spec")

    assert len(config.license_sources) != MAX_SOURCES, f"Why do you need {MAX_SOURCES}?"
    config.license_sources.append(source_spec)
    commit(config)
    return source_spec


@license_cli.cmd("source-priority", help="Set the priority of a source")
def source_priorty_cmd(
    source_spec: SourceSpecAnnotated, priority: SourcePiorityAnnotated
) -> str | None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    if isinstance(source_spec, int):
        source_index: int = source_spec - 1
    else:
        source_index = config.license_sources.index(source)

    if err := source_error(source):
        raise err from CommandArgumentError("Invalid source spec")

    config.license_sources.insert(priority - 1, source)
    priority = min(priority, len(config.license_sources))
    config.license_sources.pop(source_index)

    commit(config)
    return None


@license_cli.cmd("rm-source", help="Remove a specified source")
def rm_source_cmd(source_spec: SourceSpecAnnotated) -> None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    config.license_sources.remove(source)
    commit(config)


def source_formats_with(sources: list[SourceSpec] | None, strict: bool) -> list[str]:
    config: ReptilConfig = current_config()

    if strict:
        if not sources:
            raise CommandArgumentError("Must specify sources when in strict mode.")
        source_formats: list[str] = [get_source(config, src, True) for src in sources]
    else:
        source_formats: list[str] = [
            *[get_source(config, src, True) for src in sources or []],
            *[get_source(config, src, False) for src in config.license_sources],
        ]

    if not source_formats:
        raise ConfigurationError("No configured sources.")

    i = 0
    while i < len(source_formats):
        if err := source_error(source_formats[i]):
            raise err
        else:
            i += 1

    return source_formats


async def fetch(
    template: str, source: list[SourceSpec] | None, strict: bool
) -> ResolvingState:
    source_formats: list[str] = source_formats_with(source, strict)
    if not source_formats:
        raise CommandArgumentError("No sources for specified domains")

    printer: TaskStatusPrinter = TaskStatusPrinter()
    status_print_recieved: str = printer.ansi_guard(
        SGR(GREEN_DISPLAY, BOLD_OR_INCREASED_INTENSITY)
    )
    status_print_fetching: str = printer.ansi_guard(SGR(SLOWLY_BLINKING))
    status_print_scr_reset: str = printer.ansi_guard(SGR(DEFAULT_RENDITION))
    status_print_error_print_red: str = printer.ansi_guard(
        SGR(RED_DISPLAY, SLOWLY_BLINKING)
    )
    error_print_red: str = printer.ansi_guard(
        SGR(RED_DISPLAY, BOLD_OR_INCREASED_INTENSITY)
    )
    error_print_scr_reset: str = printer.ansi_guard(SGR(DEFAULT_RENDITION))

    printer.final_print(
        f"Using sources:\n{'\n'.join(f'{i + 1}:{source}' for i, source in enumerate(source_formats))}"
    )

    def on_step(resolve_step: ResolveStep) -> None:
        if resolve_step.exception_raised:
            printer.error_print(
                f"{error_print_red}{resolve_step.exception_raised.name}: {resolve_step.exception_raised.task.exception().__class__.__name__}"
                f" from source {resolve_step.exception_raised.current_source_index + 1}{error_print_scr_reset}"
                f": {resolve_step.exception_raised.task.exception()}"
            )
        current_status_string: str = "Current Status:\n"
        for i, resolving in enumerate(resolve_step.all):
            current_status_string += f"{resolving.name}: "
            if not resolving.task.done():
                current_status_string += f"Fetching from {resolving.current_source_index + 1}{status_print_fetching}...{status_print_scr_reset}"
            elif resolving.task.exception():
                current_status_string += f"{status_print_error_print_red}Error fetching from {resolving.current_source_index + 1}.{status_print_scr_reset}"
            else:
                current_status_string += f"{status_print_recieved}Received from {resolving.current_source_index + 1}!{status_print_scr_reset}"
            if i != len(resolve_step.all) - 1:
                current_status_string += "\n"

        printer.status_print(current_status_string)

    resolver: Resolver = Resolver(source_formats, scheme_handlers, on_step)
    try:
        resolved_templates: list[ResolvingState] = await resolver.resolve((template,))
    except NameNotFoundError:
        on_step(ResolveStep(None, resolver.partial_states))
        raise
    finally:
        printer.status_done()

    return resolved_templates[0]


@license_cli.cmd(help="Show template identifiers.")
async def identifiers(
    template: str,
    *,
    source: Annotated[
        list[SourceSpec] | None,
        AnnotationPreview(f"{SOURCE_SPEC_ANNOTATION_PREVIEW}..."),
        DefaultPreview("<configured>"),
    ] = None,
    strict: bool = False,
) -> None:
    resolving_state: ResolvingState = await fetch(template, source, strict)
    resolved_template: string.Template = string.Template(resolving_state.task.result())
    print("\n".join(resolved_template.get_identifiers()))


@license_cli.cmd(help="Template out license.")
async def template(
    template: str,
    /,
    *substitution: Substitutions,
    source: Annotated[
        list[SourceSpec] | None,
        AnnotationPreview(f"{SOURCE_SPEC_ANNOTATION_PREVIEW}..."),
        DefaultPreview("<configured>"),
    ] = None,
    strict: bool = False,
) -> None:
    resolving_state: ResolvingState = await fetch(template, source, strict)
    resolved_template: string.Template = string.Template(resolving_state.task.result())
    mappings: dict[str, str] = dict(substitution)
    identifiers: list[str] = resolved_template.get_identifiers()
    if len(mappings) != len(resolved_template.get_identifiers()) or any(
        mapped not in identifiers for mapped in mappings
    ):
        raise CommandArgumentError(
            f"Invalid substitutions provided. Valid are {', '.join(f"'{ident}'" for ident in identifiers)}"
        )

    print(resolved_template.substitute(mappings))
