"""Parse untrusted documents in separate processes that can be killed.

HTML parsing takes quadratic time on some inputs: 250 KB of nested <div> tags cost seconds, and
5 MB would cost hours. No check in advance is reliable, because it would have to parse HTML itself.
A thread cannot be stopped, but a process can. It also survives a crash in the native parser, and
lets parsing use more than one CPU core.
"""

import asyncio
import multiprocessing
import resource
import signal
from collections.abc import Callable
from types import TracebackType
from typing import Self

from pebble import ProcessExpired, ProcessPool

TIME_LIMIT_SECONDS = 5.0
MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024
_TASKS_PER_PROCESS = 1_000


class ParseAbortedError(Exception):
    """The document needed too much time or memory, or crashed the parser."""


def _limit_process() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    # Ctrl+C reaches the whole process group. The crawler decides when we stop.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # Die at once on SIGTERM. A Python handler could not run while the native parser is busy.
    signal.signal(signal.SIGTERM, signal.SIG_DFL)


class Sandbox:
    def __init__(self, processes: int, *, time_limit_seconds: float = TIME_LIMIT_SECONDS) -> None:
        self._time_limit = time_limit_seconds
        self._pool = ProcessPool(
            max_workers=processes,
            max_tasks=_TASKS_PER_PROCESS,
            initializer=_limit_process,
            context=multiprocessing.get_context("spawn"),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._pool.stop()  # type: ignore[no-untyped-call]
        await asyncio.to_thread(self._pool.join)

    async def run[**P, T](self, function: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        """Call a module-level function in another process. Its own exceptions pass through."""
        future = self._pool.schedule(function, args=args, kwargs=kwargs, timeout=self._time_limit)
        try:
            result: T = await asyncio.wrap_future(future)
        except (TimeoutError, MemoryError, ProcessExpired) as error:
            raise ParseAbortedError(type(error).__name__) from error
        return result
