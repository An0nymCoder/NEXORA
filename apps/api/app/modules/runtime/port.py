from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.schemas.runtime import (
    RuntimeEvent,
    RuntimeExecutionResult,
    RuntimeIdentity,
    RuntimeInstructionRequest,
    RuntimeSessionHandle,
    RuntimeSessionStatus,
)


class AgentRuntimePort(ABC):
    """Port abstracting agentic runtime engines behind NEXORA governance."""

    @abstractmethod
    def identify(self) -> RuntimeIdentity:
        """Return the identity, binary path, and simulation status of this runtime."""

    @abstractmethod
    async def start_session(self, request: RuntimeInstructionRequest) -> RuntimeSessionHandle:
        """Validate governance rules and launch an isolated runtime session."""

    @abstractmethod
    def stream_events(self, handle: RuntimeSessionHandle) -> AsyncIterator[RuntimeEvent]:
        """Yield normalized NEXORA runtime events as they arrive from the session."""

    @abstractmethod
    async def get_status(self, session_id: uuid.UUID) -> RuntimeSessionStatus:
        """Return the current lifecycle status of a tracked runtime session."""

    @abstractmethod
    async def interrupt_session(
        self,
        session_id: uuid.UUID,
        *,
        reason: str = "interrupted_by_ceo",
    ) -> bool:
        """Interrupt a running session cleanly without leaving orphan processes."""

    @abstractmethod
    async def get_result(self, session_id: uuid.UUID) -> RuntimeExecutionResult:
        """Await/fetch the final normalized execution result for a session."""

    async def run(self, request: RuntimeInstructionRequest) -> RuntimeExecutionResult:
        """Start a session, drain its event stream, and return the final result."""
        handle = await self.start_session(request)
        async for _event in self.stream_events(handle):
            pass
        return await self.get_result(handle.session_id)
