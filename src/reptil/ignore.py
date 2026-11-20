from collections.abc import Callable
from enum import StrEnum
from typing import Annotated, Any
from urllib.parse import ParseResult, urlparse

from npycli import (
    CLI,
    Alias,
    AnnotationPreview,
    CommandArgumentError,
    DefaultPreview,
    Description,
    ParseHooks,
)
from npycli.ansi.const.sgr import (
    BOLD_OR_INCREASED_INTENSITY,
    DEFAULT_RENDITION,
    GREEN_DISPLAY,
    RED_DISPLAY,
    SLOWLY_BLINKING,
)
from npycli.ansi.sequences import SGR
from npycli.parsing import create_enum_parser

from .cli_coalesce import make_cli_coalesce_command
from .config import TAB_STRING, ReptilConfig, commit, current_config
from .console import TaskStatusPrinter
from .errors import ConfigurationError, UserError
from .help_cmd import make_help_cmd
from .parse_hooks import constrain_number_hook
from .parsers import PARSER
from .resolver import (
    InvalidSourceError,
    NameNotFoundError,
    Resolver,
    ResolveStep,
    ResolvingState,
    SchemeHandler,
    create_file_handler,
    create_http_handler,
)

MAX_SOURCES: int = 2**32


ignore_cli: CLI = CLI("ignore", parser=PARSER)

sub_clis: tuple[CLI, ...] = ()
for sub_cli in sub_clis:
    ignore_cli.add_command(make_cli_coalesce_command(ignore_cli, sub_cli))

description: str = f"{ignore_cli.title} CLI." + (
    f" Sub-CLIS:\n{'\n'.join([f'{TAB_STRING}{cli.title}' for cli in sub_clis])}"
    if sub_clis
    else ""
)
ignore_cli.add_command(make_help_cmd(ignore_cli, description))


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


class SchemeDomain(StrEnum):
    Local = "local"
    Internet = "internet"


ignore_cli.parser.parsers[SchemeDomain] = create_enum_parser(SchemeDomain)
ignore_cli.parser.parsers[SourceSpec] = lambda s: int(s) if s.isdigit() else s


scheme_handlers: dict[str, tuple[SchemeDomain, SchemeHandler]] = {
    "file": (SchemeDomain.Local, create_file_handler()),
    "http": (SchemeDomain.Internet, create_http_handler(["text/plain"])),
    "https": (SchemeDomain.Internet, create_http_handler(["text/plain"])),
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
        if source_spec > len(config.ignore_sources):
            raise UserError(f"SourceSpec by priority {source_spec} was out of range")
        return config.ignore_sources[source_spec - 1]
    assert isinstance(source_spec, str)

    if source_spec not in config.ignore_sources and not temporary:
        raise UserError(f"SourceSpec {source_spec} does not exist")

    return source_spec


def domain_of(source: str) -> SchemeDomain:
    if err := source_error(source):
        raise err
    return scheme_handlers[urlparse(source).scheme][0]


@ignore_cli.cmd(
    "source",
    help="ignore URI sources. Specify a string to add a source, or int to show source with specified priority. Must use {} where ignore template names should get placed",
)
def source_cmd(
    source_spec: OptionalSourceSpecAnnotated = None,
    domains: Annotated[bool, Description("Show domain(s)")] = False,
) -> str | None:
    config: ReptilConfig = current_config()
    if source_spec is None:
        return "\n".join(
            [
                f"{n}{(f'@{domain_of(src)}' if domains else '')}:{src}"
                for n, src in enumerate(config.ignore_sources, 1)
            ]
        )

    if isinstance(source_spec, int):
        if source_spec > len(config.ignore_sources):
            raise CommandArgumentError(
                f"Source with priority {source_spec} does not exist."
            )
        return config.ignore_sources[source_spec - 1]

    if source_spec in config.ignore_sources:
        raise CommandArgumentError(
            f"The following source is already configured: {source_spec}"
        )

    if err := source_error(source_spec):
        raise err from CommandArgumentError("Invalid source spec")

    assert len(config.ignore_sources) != MAX_SOURCES, f"Why do you need {MAX_SOURCES}?"
    config.ignore_sources.append(source_spec)
    commit(config)
    return domain_of(source_spec) if domains else None


@ignore_cli.cmd("source-priority", help="Set the priority of a source")
def source_priorty_cmd(
    source_spec: SourceSpecAnnotated, priority: SourcePiorityAnnotated
) -> str | None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    if isinstance(source_spec, int):
        source_index: int = source_spec - 1
    else:
        source_index = config.ignore_sources.index(source)

    if err := source_error(source):
        raise err from CommandArgumentError("Invalid source spec")

    priority = min(priority, len(config.ignore_sources))
    config.ignore_sources.pop(source_index)
    config.ignore_sources.insert(priority - 1, source)

    commit(config)
    return None


@ignore_cli.cmd("rm-source", help="Remove a specified source")
def rm_source_cmd(source_spec: SourceSpecAnnotated) -> None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    config.ignore_sources.remove(source)
    commit(config)


def source_formats_with(
    sources: list[SourceSpec] | None, strict: bool, domains: list[SchemeDomain]
) -> list[str]:
    config: ReptilConfig = current_config()

    if strict:
        if not sources:
            raise CommandArgumentError("Must specify sources when in strict mode.")
        source_formats: list[str] = [get_source(config, src, True) for src in sources]
    else:
        source_formats: list[str] = [
            *[get_source(config, src, True) for src in sources or []],
            *[get_source(config, src, False) for src in config.ignore_sources],
        ]

    if not source_formats:
        raise ConfigurationError("No configured sources.")

    i = 0
    while i < len(source_formats):
        if err := source_error(source_formats[i]):
            raise err
        if scheme_handlers[urlparse(source_formats[i]).scheme][0] not in domains:
            source_formats.pop(i)
        else:
            i += 1

    return source_formats


def template_command_verify_arguments(
    *templates: str, domain: list[SchemeDomain] | None, header: str, footer: str
) -> None:
    domain = domain or [d for d in SchemeDomain]

    if header.count("{}") != 1:
        raise CommandArgumentError(
            "'header' must contain one '{}' for the template name"
        )
    if not all(line.startswith("#") for line in header.splitlines()):
        raise CommandArgumentError(
            "'header' lines must start with '#' since they should be comments."
        )

    if footer.count("{}") != 1:
        raise CommandArgumentError(
            "'footer' must contain one '{}' for the template name"
        )
    if not all(line.startswith("#") for line in footer.splitlines()):
        raise CommandArgumentError(
            "'footer' lines must start with '#' since they should be comments."
        )

    if not templates:
        raise CommandArgumentError("Must enter at least one template")

    for template in templates:
        if not template:
            raise CommandArgumentError("Must not have empty template name")
        if (scheme := urlparse(template).scheme) and scheme_handlers[scheme][
            0
        ] not in domain:
            raise InvalidSourceError(
                template, f"scheme {scheme} not within specified domains"
            )


@ignore_cli.cmd(help="Create templates")
async def template(
    *templates: str,
    source: Annotated[
        list[SourceSpec] | None,
        AnnotationPreview(f"{SOURCE_SPEC_ANNOTATION_PREVIEW}..."),
        DefaultPreview("<configured>"),
    ] = None,
    strict: Annotated[
        bool,
        Description(
            "Whether to strictly use sources listed along with this command (False -> exented configured)."
        ),
    ] = False,
    domain: Annotated[
        list[SchemeDomain] | None,
        AnnotationPreview("SchemeDomain..."),
        DefaultPreview("*"),
    ] = None,
    separator: Annotated[str, Description("The separator between templates")] = "\n",
    header: Annotated[
        str, Description("The header for the template. Use {} for the template name")
    ] = "# > {}",
    footer: Annotated[
        str, Description("The footer for the template. Use {} for the template name")
    ] = "# < {}",
):
    domain = domain or [d for d in SchemeDomain]
    template_command_verify_arguments(
        *templates, domain=domain, header=header, footer=footer
    )
    source_formats: list[str] = source_formats_with(source, strict, domain)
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

    resolver: Resolver = Resolver(
        source_formats,
        {scheme: handler for scheme, (_, handler) in scheme_handlers.items()},
        on_step,
    )
    try:
        resolved_templates: list[ResolvingState] = await resolver.resolve(templates)
    except NameNotFoundError:
        on_step(ResolveStep(None, resolver.partial_states))
        raise
    finally:
        printer.status_done()

    built: str = separator.join(
        f"{(f'{header.format(resolved.name)}\n' if header else '')}{resolved.task.result()}{(f'{footer.format(resolved.name)}\n' if footer else '')}"
        for resolved in resolved_templates
    )
    print(built, end=("" if built.endswith("\n") else "\n"), flush=True)
