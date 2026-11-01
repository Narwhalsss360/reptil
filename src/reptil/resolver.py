from __future__ import annotations

from asyncio import FIRST_COMPLETED, Task, create_task, wait
from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import ParseResult, urlparse, urlunparse

import aiofiles
from aiohttp import ClientResponseError, ClientSession

from .errors import UserError


class InvalidSourceError(UserError):
    def __init__(self, source: str, reason: str, *args: Any) -> None:
        self.source: str = source
        self.reason: str = reason
        super().__init__(f"{source}: {reason}", *args)


class NameNotFoundError(UserError):
    def __init__(self, name: str, *args: Any) -> None:
        self.name: str = name
        super().__init__(f"Could not resolve: {name}.", *args)


class InvalidContentType(NameNotFoundError):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)


type SchemeHandler = Callable[[ParseResult], Coroutine[Any, Any, str]]


def create_file_handler(
    not_found_exception_type: type[Exception] = NameNotFoundError,
) -> SchemeHandler:
    async def file_handler(url: ParseResult) -> str:
        assert url.scheme == "file"

        if url.params:
            raise InvalidSourceError(urlunparse(url), "Source cannot have params")
        if url.query:
            raise InvalidSourceError(urlunparse(url), "Source cannot have query")

        path: Path = Path(f"{url.netloc}{url.path}")
        if not path.exists():
            raise not_found_exception_type(f"Template {path} not found")

        async with aiofiles.open(path, "r") as template_file:
            return await template_file.read()

    return file_handler


def create_http_handler(
    content_types: list[str],
    not_found_exception_type: type[Exception] = NameNotFoundError,
) -> SchemeHandler:
    async def http_handler(url: ParseResult) -> str:
        assert url.scheme in ("http", "https")

        try:
            async with (
                ClientSession() as http_client_session,
                http_client_session.get(
                    urlunparse(url), raise_for_status=True
                ) as response,
            ):
                if response.content_type not in content_types:
                    raise InvalidContentType(
                        f"Content-Type of {response.content_type} for {urlunparse(url)} is unsupported."
                    )

                return await response.text()
        except ClientResponseError as err:
            if err.status != 404:
                raise
            raise not_found_exception_type(*err.args) from err

    return http_handler


@dataclass
class ResolvingState:
    name: str
    current_source_index: int
    task: Task[str]


@dataclass
class ResolveStep:
    exception_raised: ResolvingState | None
    all: list[ResolvingState]


class Resolver:
    def __init__(
        self,
        source_formats: list[str],
        scheme_handlers: dict[str, SchemeHandler],
        on_step: Callable[[ResolveStep], None] | None = None,
    ) -> None:
        if not source_formats:
            raise ValueError("No sources for were specified")
        self.source_formats: list[str] = source_formats
        self.scheme_handlers: dict[str, SchemeHandler] = scheme_handlers
        self.on_step: Callable[[ResolveStep], None] = on_step or (lambda _: None)
        self._partial_states: list[ResolvingState] | None = None

    @property
    def partial_states(self) -> list[ResolvingState]:
        assert self._partial_states is not None, (
            "This may only be invoked if Resolver.resolve(...) could not resolve a name"
        )
        return self._partial_states

    async def resolve(self, names: Iterable[str]) -> list[ResolvingState]:
        if not names:
            return []

        for name in names:
            if (scheme := urlparse(name).scheme) and scheme not in self.scheme_handlers:
                raise InvalidSourceError(name, f"Unsupported scheme: {scheme}")

        first_source_parsed: ParseResult = urlparse(self.source_formats[0])
        resolving_states: list[ResolvingState] = []

        for name in names:
            as_url: ParseResult = urlparse(name)
            if as_url.scheme:
                assert as_url.scheme in self.scheme_handlers
                resolving_states.append(
                    ResolvingState(
                        name,
                        -1,
                        create_task(self.scheme_handlers[as_url.scheme](as_url)),
                    )
                )
                continue
            resolving_states.append(
                ResolvingState(
                    name,
                    0,
                    create_task(
                        self.scheme_handlers[first_source_parsed.scheme](
                            urlparse(self.source_formats[0].format(name))
                        )
                    ),
                )
            )
        unresolved: list[ResolvingState] = resolving_states.copy()

        self.on_step(ResolveStep(None, resolving_states))
        has_incomplete: bool = True
        while has_incomplete:
            await wait(
                (resolving.task for resolving in unresolved),
                return_when=FIRST_COMPLETED,
            )

            has_incomplete = False
            i: int = 0
            while i < len(unresolved):
                resolving: ResolvingState = unresolved[i]
                if not resolving.task.done():
                    has_incomplete = True
                    i += 1
                    continue

                if not resolving.task.exception():
                    unresolved.pop(i)
                    continue
                i += 1
                has_incomplete = True

                if resolving.current_source_index + 1 == len(self.source_formats):
                    self._partial_states = resolving_states
                    raise NameNotFoundError(
                        resolving.name
                    ) from resolving.task.exception()

                if isinstance(resolving.task.exception(), Exception):
                    self.on_step(ResolveStep(resolving, resolving_states))
                resolving.current_source_index += 1

                source_format: str = self.source_formats[resolving.current_source_index]
                source_format_parsed: ParseResult = urlparse(source_format)
                formatted_parsed: ParseResult = urlparse(
                    source_format.format(resolving.name)
                )
                resolving.task = create_task(
                    self.scheme_handlers[source_format_parsed.scheme](formatted_parsed)
                )

            self.on_step(ResolveStep(None, resolving_states))
        return resolving_states
