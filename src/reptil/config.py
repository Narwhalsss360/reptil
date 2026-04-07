from __future__ import annotations
from pathlib import Path
from dataclasses import asdict, dataclass, field
from json import loads, dumps, JSONDecodeError
from .errors import UserError, ConfigurationError


TAB_STRING: str = " " * 4

CONFIG_PATH: Path = Path.home() / ".reptil" / "config.json"


@dataclass
class ReptilConfig:
    ignore_sources: list[str] = field(default_factory=lambda: [])
    license_sources: list[str] = field(default_factory=lambda: [])

    @staticmethod
    def from_json(json_str: str) -> ReptilConfig:
        if not isinstance(loaded := loads(json_str), dict):
            raise NotImplementedError()
        try:
            return ReptilConfig(**loaded)  # pyright: ignore[reportUnknownArgumentType]
        except JSONDecodeError as err:
            raise ConfigurationError(*err.args) from err

    def to_json(self) -> str:
        return dumps(asdict(self), indent=2)


__config__: ReptilConfig | None = None


def set_config(config_path: Path) -> ReptilConfig:
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file @ {config_path} not found")
    with open(config_path, "r") as config_file:
        __config__ = ReptilConfig.from_json(config_file.read())
    return __config__


def current_config() -> ReptilConfig:
    global __config__
    if __config__ is None:
        return set_config(CONFIG_PATH)

    return __config__


def commit(config: ReptilConfig) -> None:
    global __config__
    if not CONFIG_PATH.parent.exists():
        CONFIG_PATH.parent.mkdir(parents=True)
    if CONFIG_PATH.is_dir():
        raise UserError(f"The path {CONFIG_PATH} exists, but is a directory.")
    with open(CONFIG_PATH, "w") as config_file:
        config_file.write(config.to_json())
    __config__ = config

