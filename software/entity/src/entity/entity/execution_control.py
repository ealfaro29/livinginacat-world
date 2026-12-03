"""Cooperative control at model decisions and at the start of physical gestures."""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar


class TaskStopped(Exception):
    """The operator stopped this task before it could continue."""


class Execution:
    def __init__(self, tasks, task_id):
        self.tasks = tasks
        self.task_id = task_id
        self.loop = asyncio.get_running_loop()
        self.closed = False
        self.terminal_profile_at: float | None = None
        self.profile_identity: tuple[str, str, float, str, bool] | None = None
        self.waiters: set[asyncio.Task] = set()

    async def admit_gesture(self):
        if self.closed:
            raise TaskStopped()
        waiter = asyncio.current_task()
        assert waiter is not None
        self.waiters.add(waiter)
        try:
            await self.tasks.before_gesture(self.task_id)
        except asyncio.CancelledError:
            raise TaskStopped() from None
        finally:
            self.waiters.discard(waiter)

    def close(self):
        # A shutdown or timeout can end the dispatcher while a worker is
        # waiting, safely parked before its next gesture.
        self.closed = True
        for waiter in self.waiters:
            waiter.cancel()


_execution: ContextVar[Execution | None] = ContextVar("entity_execution", default=None)


def current_execution():
    return _execution.get()


@contextmanager
def bind_execution(tasks, task_id):
    current = _execution.get()
    if current is not None and current.tasks is tasks and current.task_id == task_id:
        yield current
        return
    execution = Execution(tasks, task_id)
    token = _execution.set(execution)
    try:
        yield execution
    finally:
        execution.close()
        _execution.reset(token)


async def checkpoint():
    execution = _execution.get()
    if execution is not None:
        if execution.closed:
            raise TaskStopped()
        await execution.tasks.checkpoint(execution.task_id)


def before_gesture():
    """Called inside the hardware worker, before committing to a new contact."""
    execution = _execution.get()
    if execution is not None:
        asyncio.run_coroutine_threadsafe(
            execution.admit_gesture(), execution.loop
        ).result()
