debug: bool = False


def set_debug() -> None:
    global debug
    debug = True


def debugging_mode() -> bool:
    return debug
