from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from typing import TypeVar


T = TypeVar("T")


class AsyncWorker:
    """Runs network-heavy asyncio work away from Tk's main thread."""

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name="mmp-async", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_forever()
        finally:
            try:
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                if pending:
                    self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            try:
                if not self._loop.is_closed():
                    self._loop.close()
            except Exception:
                pass

    def submit(self, coro: Awaitable[T], callback: Callable[[Future[T]], None] | None = None) -> Future[T]:
        if self._stopped or self._loop.is_closed():
            if hasattr(coro, "close"):
                try:
                    coro.close()
                except Exception:
                    pass
            fut: Future[T] = Future()
            fut.cancel()
            return fut
        try:
            future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        except RuntimeError:
            if hasattr(coro, "close"):
                try:
                    coro.close()
                except Exception:
                    pass
            fut = Future()
            fut.cancel()
            return fut
        if callback is not None:
            future.add_done_callback(callback)
        return future

    def stop(self) -> None:
        self._stopped = True
        if not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except RuntimeError:
                pass
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.0)
