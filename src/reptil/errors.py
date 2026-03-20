from typing import Any


class UserError(Exception):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)


class ConfigurationError(UserError):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
