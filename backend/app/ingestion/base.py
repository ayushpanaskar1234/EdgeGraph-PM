"""Small contract shared by present and future source adapters."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

RecordSink = Callable[[dict[str, Any]], bool]


class DataSourceAdapter(Protocol):
    async def start(self, session_id: str, sink: RecordSink) -> None: ...

    async def stop(self) -> None: ...
