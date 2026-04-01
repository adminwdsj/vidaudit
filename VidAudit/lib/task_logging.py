from __future__ import annotations

import builtins
import contextvars
import threading
from collections.abc import Callable
from concurrent.futures import Executor
from contextlib import contextmanager

_PrintSink = Callable[[str], None]

_TASK_PRINT_SINK: contextvars.ContextVar[_PrintSink | None] = contextvars.ContextVar("task_print_sink", default=None)
_ROUTER_LOCK = threading.Lock()
_ROUTER_INSTALLED = False
_ORIGINAL_PRINT = builtins.print


def _stringify_print(*args, **kwargs) -> str:
    sep = kwargs.get("sep", " ")
    end = kwargs.get("end", "\n")
    text = sep.join(str(arg) for arg in args)
    if end and end != "\n":
        text += end
    return text.strip()


def install_print_router() -> None:
    global _ROUTER_INSTALLED
    with _ROUTER_LOCK:
        if _ROUTER_INSTALLED:
            return

        original_print = builtins.print

        def routed_print(*args, **kwargs):
            original_print(*args, **kwargs)
            sink = _TASK_PRINT_SINK.get()
            if sink is None:
                return
            text = _stringify_print(*args, **kwargs)
            if text:
                sink(text)

        builtins.print = routed_print
        _ROUTER_INSTALLED = True


@contextmanager
def task_print_context(sink: _PrintSink):
    token = _TASK_PRINT_SINK.set(sink)
    try:
        yield
    finally:
        _TASK_PRINT_SINK.reset(token)


def bind_print_context(fn: Callable, /, *args, **kwargs):
    sink = _TASK_PRINT_SINK.get()

    def runner():
        if sink is None:
            return fn(*args, **kwargs)
        with task_print_context(sink):
            return fn(*args, **kwargs)

    return runner


def submit_with_print_context(executor: Executor, fn: Callable, /, *args, **kwargs):
    return executor.submit(bind_print_context(fn, *args, **kwargs))
