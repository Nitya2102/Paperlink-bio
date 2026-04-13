"""
A2A Dispatcher — Routes messages between agents and logs everything to Supabase.
Every send/receive appears in the Agent Debate Panel in the frontend.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Any, Callable, Awaitable

from a2a.protocol import A2AMessage, A2AResponse

logger = logging.getLogger("a2a.dispatcher")


class A2ADispatcher:
    """Central message dispatcher for A2A agent communication."""

    def __init__(self, db_client=None):
        self._agents: dict[str, Callable[[A2AMessage], Awaitable[A2AResponse]]] = {}
        self.db = db_client
        self.message_log: list[dict] = []  # in-memory fallback if no DB

    def register_agent(self, name: str, handler_fn: Callable[[A2AMessage], Awaitable[A2AResponse]]):
        """Register an agent's handler function."""
        self._agents[name] = handler_fn
        logger.info(f"Registered agent: {name}")

    @property
    def registered_agents(self) -> list[str]:
        return list(self._agents.keys())

    async def _log_to_supabase(self, run_id: str, agent_name: str, message_type: str,
                                content: str, metadata: dict | None = None):
        """Log a message to the agent_messages table for the debate panel."""
        record = {
            "run_id": run_id,
            "agent_name": agent_name,
            "message_type": message_type,
            "content": content,
            "metadata": metadata or {},
        }
        self.message_log.append(record)
        if self.db:
            try:
                self.db.table("agent_messages").insert(record).execute()
            except Exception as e:
                logger.error(f"Failed to log agent message: {e}")

    async def send(self, message: A2AMessage) -> A2AResponse:
        """Send a message to a specific agent and await its response."""
        recipient = message.recipient
        if recipient not in self._agents:
            error_msg = f"Agent '{recipient}' not registered. Available: {list(self._agents.keys())}"
            logger.error(error_msg)
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender="dispatcher",
                status="error",
                error=error_msg,
            )

        # Log the outgoing task message
        task_summary = f"[{message.sender} → {recipient}] Task: {message.task}"
        await self._log_to_supabase(
            run_id=message.run_id,
            agent_name=message.sender,
            message_type="task",
            content=task_summary,
            metadata={"task": message.task, "recipient": recipient,
                       "payload_keys": list(message.payload.keys()) if message.payload else []},
        )

        # Dispatch to agent
        try:
            handler = self._agents[recipient]
            response = await handler(message)
        except Exception as e:
            logger.exception(f"Agent '{recipient}' raised an exception")
            response = A2AResponse(
                correlation_id=message.correlation_id,
                sender=recipient,
                status="error",
                error=str(e),
            )

        # Log the response
        resp_summary = (
            f"[{recipient} → {message.sender}] Status: {response.status}"
            + (f" | Error: {response.error}" if response.error else "")
        )
        result_meta = {}
        if response.result and isinstance(response.result, dict):
            result_meta = {k: (len(v) if isinstance(v, list) else type(v).__name__)
                          for k, v in response.result.items()}
        elif response.result and isinstance(response.result, list):
            result_meta = {"result_count": len(response.result)}

        await self._log_to_supabase(
            run_id=message.run_id,
            agent_name=recipient,
            message_type="response",
            content=resp_summary,
            metadata={"status": response.status, "result_summary": result_meta},
        )

        return response

    async def broadcast(self, sender: str, task: str, payload: dict[str, Any],
                        run_id: str, exclude: list[str] | None = None,
                        targets: list[str] | None = None) -> dict[str, A2AResponse]:
        """Broadcast a task to multiple agents in parallel."""
        exclude = exclude or []
        recipients = targets if targets else [
            name for name in self._agents if name not in exclude and name != sender
        ]

        # Log broadcast
        await self._log_to_supabase(
            run_id=run_id,
            agent_name=sender,
            message_type="broadcast",
            content=f"[{sender}] Broadcasting '{task}' to {len(recipients)} agents: {recipients}",
            metadata={"task": task, "recipients": recipients},
        )

        # Send to all targets in parallel
        async def _send_one(recipient: str) -> tuple[str, A2AResponse]:
            msg = A2AMessage(
                sender=sender,
                recipient=recipient,
                task=task,
                payload=payload,
                run_id=run_id,
            )
            resp = await self.send(msg)
            return recipient, resp

        results = await asyncio.gather(*[_send_one(r) for r in recipients], return_exceptions=True)

        responses: dict[str, A2AResponse] = {}
        for item in results:
            if isinstance(item, Exception):
                logger.error(f"Broadcast exception: {item}")
                continue
            name, resp = item
            responses[name] = resp

        return responses
