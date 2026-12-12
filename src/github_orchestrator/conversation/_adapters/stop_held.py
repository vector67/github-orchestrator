import signal
import threading
from collections.abc import Generator
from contextlib import contextmanager
from types import FrameType


class _Hold:
    depth = 0


@contextmanager
def stop_held() -> Generator[None]:
    previous = signal.getsignal(signal.SIGTERM)
    if (_Hold.depth or previous is None
            or threading.current_thread() is not threading.main_thread()):
        yield
        return
    caught: list[int] = []

    def hold(signum: int, _frame: FrameType | None) -> None:
        caught.append(signum)

    signal.signal(signal.SIGTERM, hold)
    _Hold.depth += 1
    try:
        yield
    finally:
        _Hold.depth -= 1
        signal.signal(signal.SIGTERM, previous)
        if caught:
            signal.raise_signal(signal.SIGTERM)
