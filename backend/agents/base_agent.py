"""
BaseAgent — Abstract base class for all PaperLink Bio agents.
Every agent communicates only via the A2A dispatcher and calls tools via MCP HTTP endpoints.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Any, Optional

import httpx

from a2a.protocol import A2AMessage, A2AResponse

logger = logging.getLogger("agents.base")


class BaseAgent:
    """Base class for all agents in the PaperLink Bio pipeline."""

    def __init__(self, name: str, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        self.name = name
        self.dispatcher = dispatcher
        self.db = db
        self.mcp_base_url = mcp_base_url.rstrip("/")
        self._http_client: httpx.AsyncClient | None = None

    def _get_http(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=60.0)
        return self._http_client

    async def call_mcp(self, tool: str, **kwargs) -> dict:
        """Call an MCP tool via HTTP POST to /mcp/<tool> with exponential backoff retry."""
        url = f"{self.mcp_base_url}/mcp/{tool}"
        client = self._get_http()
        last_error: Exception | None = None

        for attempt in range(6):
            try:
                resp = await client.post(url, json=kwargs)
                resp.raise_for_status()
                return resp.json()
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 503):
                    wait_secs = (2 ** attempt) + 1  # 2s, 3s, 5s, 9s, 17s
                    logger.warning(
                        f"[{self.name}] MCP {tool} rate-limited "
                        f"(HTTP {e.response.status_code}), retry {attempt + 1}/6 in {wait_secs}s"
                    )
                    await asyncio.sleep(wait_secs)
                    last_error = e
                else:
                    logger.error(f"[{self.name}] MCP call {tool} failed: {e}")
                    return {"tool": tool, "error": str(e), "result": None}
            except Exception as e:
                logger.error(f"[{self.name}] MCP call {tool} failed: {e}")
                return {"tool": tool, "error": str(e), "result": None}

        logger.error(f"[{self.name}] MCP {tool} failed after 6 retries: {last_error}")
        return {"tool": tool, "error": str(last_error), "result": None}

    async def log_message(self, run_id: str, message_type: str, content: str,
                          metadata: dict | None = None):
        """Log a message to the agent_messages table."""
        record = {
            "run_id": run_id,
            "agent_name": self.name,
            "message_type": message_type,
            "content": content,
            "metadata": metadata or {},
        }
        try:
            if self.db:
                self.db.table("agent_messages").insert(record).execute()
        except Exception as e:
            logger.error(f"[{self.name}] Failed to log message: {e}")

    async def handle(self, message: A2AMessage) -> A2AResponse:
        """Override in subclass to handle incoming A2A messages."""
        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="error",
            error=f"handle() not implemented for {self.name}",
        )
