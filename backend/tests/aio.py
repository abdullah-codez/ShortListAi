"""Run `async def` tests without a plugin (the project's tests use asyncio.run)."""

import asyncio
import functools
from collections.abc import Awaitable, Callable


def sync[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, R]:
    @functools.wraps(fn)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        return asyncio.run(fn(*args, **kwargs), loop_factory=asyncio.SelectorEventLoop)  # type: ignore[arg-type]

    return run


__all__ = ["sync"]
