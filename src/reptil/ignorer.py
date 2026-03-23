from io import StringIO
from pathlib import Path
from sys import stderr
from typing import Annotated, Callable, Coroutine, Optional, Any, TextIO
from urllib.parse import urlparse, ParseResult, urlunparse
from enum import StrEnum
from asyncio import Task, create_task, wait, FIRST_COMPLETED
import aiofiles
from aiohttp import ClientResponseError, ClientSession
from npycli import CLI, Alias, AnnotationPreview, CommandArgumentError, DefaultPreview, Description, ParseHooks
from npycli.ansi import FOREGROUND_GREEN, SCR_RESET, SELECT_CHARACTER_RENDITION, SET_BLINKING_MODE, ANSIControl
from npycli.parsing import create_enum_parser
from .console import InPlacePrint, status_tty
from .config import TAB_STRING, ReptilConfig, commit, current_config
from .parse_hooks import constrain_number_hook
from .errors import ConfigurationError, UserError
from .help_cmd import make_help_cmd
from .cli_coalesce import make_cli_coalesce_command
from .parsers import parsers
from .handlers import ERROR_FATAL_RENDITION, RESET_RENDITION


MAX_SOURCES: int = 2**32


ignorer_cli: CLI = CLI("ignorer", parsers=parsers)

sub_clis: tuple[CLI, ...] = tuple()
for sub_cli in sub_clis:
    ignorer_cli.add_command(make_cli_coalesce_command(ignorer_cli, sub_cli))

description: str = f"{ignorer_cli.title} CLI." + (f" Sub-CLIS:\n{"\n".join([f"{TAB_STRING}{cli.title}" for cli in sub_clis])}" if sub_clis else "")
ignorer_cli.add_command(make_help_cmd(ignorer_cli, description))


CONSTRAIN_PRIORITY_POST_HOOK: Callable[[int], Any] = constrain_number_hook((int,), 1, MAX_SOURCES, exception_message="Lowest priority is 1")


class InvalidSourceError(UserError):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)


class TemplateNotFoundError(UserError):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)


class InvalidContentType(TemplateNotFoundError):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)


SOURCE_SPEC_PARAMETER_NAME = "source-spec"
SOURCE_SPEC_ANNOTATION_PREVIEW = "SourceSpec(source: str | by priority: int)"
type SourceSpec = int | str
type SourceSpecAnnotated = Annotated[
    SourceSpec,
    Alias(SOURCE_SPEC_PARAMETER_NAME, private=True),
    AnnotationPreview(SOURCE_SPEC_ANNOTATION_PREVIEW),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK)
]
type OptionalSourceSpecAnnotated = Annotated[
    Optional[SourceSpec],
    Alias(SOURCE_SPEC_PARAMETER_NAME, private=True),
    AnnotationPreview(SOURCE_SPEC_ANNOTATION_PREVIEW),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK)
]


type SourcePriority = int
type SourcePiorityAnnotated = Annotated[
    SourcePriority,
    AnnotationPreview("SourcePriority(int)"),
    ParseHooks(post=CONSTRAIN_PRIORITY_POST_HOOK)
]


class SchemeDomain(StrEnum):
    Local = "local"
    Internet = "internet"


ignorer_cli.parsers[SchemeDomain] = create_enum_parser(SchemeDomain)
ignorer_cli.parsers[SourceSpec] = lambda s: int(s) if s.isdigit() else s

type SchemeHandler = tuple[SchemeDomain, Callable[[ParseResult], Coroutine[Any, Any, str]]]


async def file_handler(url: ParseResult) -> str:
    assert url.scheme == "file"

    if url.params:
        raise InvalidSourceError(f"Source cannot have params: {urlunparse(url)}")
    if url.query:
        raise InvalidSourceError(f"Source cannot have query: {urlunparse(url)}")

    path: Path = Path(f"{url.netloc}{url.path}")
    if not path.exists():
        raise TemplateNotFoundError(f"{url.scheme} scheme: Template {path} not found")

    async with aiofiles.open(path, "r") as template_file:
        return await template_file.read()


http_client_session: ClientSession | None = None


async def http_handler(url: ParseResult) -> str:
    assert url.scheme in ("http", "https")
    global http_client_session
    if http_client_session is None:
        http_client_session = ClientSession()

    try:
        async with http_client_session.get(urlunparse(url), raise_for_status=True) as response:
            if not response.content_type.startswith("text/plain"):
                raise InvalidContentType(f"Content-Type for {urlunparse(url)} was not text/plain")

            return await response.text()
    except ClientResponseError as err:
        if err.status != 404:
            raise
        raise TemplateNotFoundError(*err.args) from err


scheme_handlers: dict[str, SchemeHandler] = {
    "file": (SchemeDomain.Local, file_handler),
    "http": (SchemeDomain.Internet, http_handler),
    "https": (SchemeDomain.Internet, http_handler)
}


def source_error(source_str: str) -> InvalidSourceError | None:
    if source_str.count("{}") != 1:
        return InvalidSourceError("All sources must have a {} format placeholder.")

    parsed: ParseResult = urlparse(source_str)
    if parsed.scheme not in scheme_handlers:
        return InvalidSourceError(f"Unsupported scheme: {parsed.scheme}")

    return None


def get_source(config: ReptilConfig, source_spec: OptionalSourceSpecAnnotated, temporary: bool) -> str:
    if isinstance(source_spec, int):
        if source_spec > len(config.ignorer_sources):
            raise UserError(f"SourceSpec by priority {source_spec} was out of range")
        return config.ignorer_sources[source_spec - 1]
    assert isinstance(source_spec, str)

    if source_spec not in config.ignorer_sources and not temporary:
        raise UserError(f"SourceSpec {source_spec} does not exist")

    return source_spec


def domain_of(source: str) -> SchemeDomain:
    if err := source_error(source):
        raise err
    return scheme_handlers[urlparse(source).scheme][0]


@ignorer_cli.cmd(
    "source",
    help="Ignorer URI sources. Specify a string to add a source, or int to show source with specified priority. Must use {} where ignore template names should get placed"
)
def source_cmd(
    source_spec: OptionalSourceSpecAnnotated = None,
    domains: Annotated[bool, Description("Show domain(s)")] = False
) -> str | None:
    config: ReptilConfig = current_config()
    if source_spec is None:
        return "\n".join([f"{n}{(f"@{domain_of(src)}" if domains else "")}:{src}" for n, src in enumerate(config.ignorer_sources, 1)])

    if isinstance(source_spec, int):
        if source_spec > len(config.ignorer_sources):
            raise CommandArgumentError(f"Source with priority {source_spec} does not exist.")
        return config.ignorer_sources[source_spec - 1]

    if source_spec in config.ignorer_sources:
        raise CommandArgumentError(f"The following source is already configured: {source_spec}")

    if err := source_error(source_spec):
        raise err from CommandArgumentError("Invalid source spec")

    assert len(config.ignorer_sources) != MAX_SOURCES, f"Why do you need {MAX_SOURCES}?"
    config.ignorer_sources.append(source_spec)
    commit(config)
    return domain_of(source_spec) if domains else None


@ignorer_cli.cmd("source-priority", help="Set the priority of a source")
def source_priorty_cmd(
    source_spec: SourceSpecAnnotated,
    priority: SourcePiorityAnnotated
) -> str | None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    if isinstance(source_spec, int):
        source_index: int = source_spec - 1
    else:
        source_index = config.ignorer_sources.index(source)

    if err := source_error(source):
        raise err from CommandArgumentError("Invalid source spec")

    priority = min(priority, len(config.ignorer_sources))
    config.ignorer_sources.pop(source_index)
    config.ignorer_sources.insert(priority - 1, source)

    commit(config)
    return None


@ignorer_cli.cmd("rm-source", help="Remove a specified source")
def rm_source_cmd(source_spec: SourceSpecAnnotated) -> None:
    config: ReptilConfig = current_config()
    source: str = get_source(config, source_spec, False)
    config.ignorer_sources.remove(source)
    commit(config)


def source_formats_with(
    sources: Optional[list[SourceSpec]],
    strict: bool,
    domains: list[SchemeDomain]
) -> list[str]:
    config: ReptilConfig = current_config()

    if strict:
        if not sources:
            raise CommandArgumentError("Must specify sources when in strict mode.")
        source_formats: list[str] = [get_source(config, src, True) for src in sources]
    else:
        source_formats: list[str] = [
            *[get_source(config, src, True) for src in sources or []],
            *[get_source(config, src, False) for src in config.ignorer_sources]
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


@ignorer_cli.cmd(help="Create templates")
async def template(
    *templates: str,
    source: Annotated[
        Optional[list[SourceSpec]],
        AnnotationPreview(f"{SOURCE_SPEC_ANNOTATION_PREVIEW}..."),
        DefaultPreview("<configured>")
    ] = None,
    strict: bool = False,
    domain: Annotated[
        Optional[list[SchemeDomain]],
        AnnotationPreview("SchemeDomain..."),
        DefaultPreview("*")
    ] = None,
    separator: Annotated[
        str,
        Description("The separator between templates")
    ] = "\n",
    header: Annotated[
        str,
        Description("The header for the template. Use {} for the template name")
    ] = "# > {}",
    footer: Annotated[
        str,
        Description("The footer for the template. Use {} for the template name")
    ] = "# < {}"
) -> None:
    domain = domain or [d for d in SchemeDomain]

    if header.count("{}") != 1:
        raise CommandArgumentError("'header' must contain one '{}' for the template name")
    if not all(line.startswith("#") for line in header.splitlines()):
        raise CommandArgumentError("'header' lines must start with '#' since they should be comments.")

    if footer.count("{}") != 1:
        raise CommandArgumentError("'footer' must contain one '{}' for the template name")
    if not all(line.startswith("#") for line in footer.splitlines()):
        raise CommandArgumentError("'footer' lines must start with '#' since they should be comments.")

    if not templates:
        raise CommandArgumentError("Must enter at least one template")

    for template in templates:
        if not template:
            raise CommandArgumentError("Must not have empty template name")
        if scheme := urlparse(template).scheme:
            if scheme not in scheme_handlers:
                raise InvalidSourceError(f"Unsupported scheme {scheme} for {template}")
            if scheme_handlers[scheme][0] not in domain:
                raise InvalidSourceError(f"scheme {scheme} not within specified domains")

    source_formats: list[str] = source_formats_with(source, strict, domain)
    if not source_formats:
        raise CommandArgumentError("No sources for specified domains")

    first_source_parsed: ParseResult = urlparse(source_formats[0])
    templates_indicies_tasks: list[tuple[str, int, Task[str]]] = []
    scr_reset: ANSIControl | str
    error_strings: list[str] = []
    in_place_print: InPlacePrint | None = None
    if status_file := status_tty():
        in_place_print: InPlacePrint | None = InPlacePrint(status_file)

    final_error_file: TextIO = in_place_print._file if in_place_print else stderr
    print(f"Using sources:\n{'\n'.join(f"{i + 1}:{source}" for i, source in enumerate(source_formats))}", file=status_file or final_error_file)

    def current_status(with_errors: bool = True) -> str:
        received_scr: ANSIControl | str = SELECT_CHARACTER_RENDITION.with_args(FOREGROUND_GREEN)
        fetching_scr: ANSIControl = SELECT_CHARACTER_RENDITION.with_args(SET_BLINKING_MODE)
        scr_reset: ANSIControl = SELECT_CHARACTER_RENDITION.with_args(SCR_RESET)
        return "\n".join([
            *(error_strings if with_errors else []),
            *[
                f"{template}: {(
                    f"{received_scr}Received from {index + 1}!{scr_reset}"
                    if task.done() else
                    f"{fetching_scr}Fetching from {index + 1}...{scr_reset}"
                )}"
                for template, index, task in templates_indicies_tasks
            ]
        ])

    for template in templates:
        as_url: ParseResult = urlparse(template)
        if as_url.scheme:
            assert as_url.scheme in scheme_handlers
            templates_indicies_tasks.append((
                template, -1, create_task(scheme_handlers[as_url.scheme][1](as_url))
            ))
            continue
        templates_indicies_tasks.append((
            template,
            0,
            create_task(scheme_handlers[first_source_parsed.scheme][1](urlparse(source_formats[0].format(template))))
        ))

    if in_place_print:
        in_place_print(current_status(), end="")

    has_incomplete: bool = True
    while has_incomplete:
        has_incomplete = False
        await wait((task for _, _, task in templates_indicies_tasks), return_when=FIRST_COMPLETED)
        for i in range(len(templates_indicies_tasks)):
            template, format_index, task = templates_indicies_tasks[i]
            if not task.done():
                has_incomplete = True
                continue
            if task.exception():
                has_incomplete = True
                format_index += 1
                if format_index == len(source_formats):
                    if in_place_print:
                        in_place_print.done()
                    else:
                        print("\n".join(error_strings), file=final_error_file)
                    raise TemplateNotFoundError(f"Could not resolve template name: {template}.")

                if not isinstance(task.exception(), TemplateNotFoundError):
                    buffer: StringIO = StringIO()
                    error_scr: ANSIControl | str = ERROR_FATAL_RENDITION if final_error_file.isatty() else ""
                    scr_reset: ANSIControl | str = RESET_RENDITION if final_error_file.isatty() else ""
                    print(
                        error_scr,
                        task.exception().__class__.__name__,
                        f" from source {format_index} for template '{template}': ",
                        scr_reset,
                        ": ",
                        task.exception(),
                        sep="",
                        file=buffer
                    )
                    error_strings.append(buffer.getvalue())

                source_format: str = source_formats[format_index]
                templates_indicies_tasks[i] = (
                    template,
                    format_index,
                    create_task(scheme_handlers[urlparse(source_format).scheme][1](urlparse(source_format.format(template))))
                )
                if in_place_print:
                    in_place_print(current_status(), end="")
                continue

    if in_place_print:
        in_place_print(current_status(False), end="")
        in_place_print.done()
    else:
        file: TextIO = in_place_print._file if in_place_print else stderr
        received_scr: ANSIControl | str = SELECT_CHARACTER_RENDITION.with_args(FOREGROUND_GREEN) if file.isatty() else ""
        scr_reset = SELECT_CHARACTER_RENDITION.with_args(SCR_RESET) if file.isatty() else ""
        print("\n".join([
            f"{template}: {received_scr}Received from source {index + 1}!{scr_reset}"
            for template, index, _ in templates_indicies_tasks
        ]), file=file)

    if error_strings:
        print("\n".join(error_strings), file=final_error_file)

    built: str = separator.join(
        f"{(f'{header.format(template)}\n' if header else '')}{task.result()}{(f'{footer.format(template)}\n' if footer else '')}"
        for template, _, task in templates_indicies_tasks
    )
    print(built, end=("" if built.endswith('\n') else '\n'), flush=True)
