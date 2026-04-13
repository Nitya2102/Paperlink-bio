"""
Supabase Client — Singleton client with helper functions.
"""

from __future__ import annotations
import os
import logging
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("db.supabase")

_client = None


def get_supabase_client():
    """Get or create the singleton Supabase client."""
    global _client
    if _client is not None:
        return _client

    url = os.getenv("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "") or os.getenv("SUPABASE_ANON_KEY", "")

    if not url or not key:
        logger.warning("SUPABASE_URL or SUPABASE_KEY not set — using mock client")
        return MockSupabaseClient()

    try:
        from supabase import create_client
        _client = create_client(url, key)
        logger.info("Supabase client initialized")
        return _client
    except Exception as e:
        logger.error(f"Failed to create Supabase client: {e}")
        return MockSupabaseClient()


def log_agent_message(db, run_id: str, agent_name: str, message_type: str,
                      content: str, metadata: dict | None = None):
    """Log an agent message to the agent_messages table."""
    try:
        db.table("agent_messages").insert({
            "run_id": run_id,
            "agent_name": agent_name,
            "message_type": message_type,
            "content": content,
            "metadata": metadata or {},
        }).execute()
    except Exception as e:
        logger.error(f"Failed to log agent message: {e}")


def update_run_stage(db, run_id: str, stage: str, **count_updates):
    """Update the run's current stage and optional counters."""
    update_data: dict[str, Any] = {"stage": stage}

    if "status" in count_updates:
        update_data["status"] = count_updates.pop("status")
    for key in ["paper_count", "triple_count", "insight_count"]:
        if key in count_updates:
            update_data[key] = count_updates[key]
    if "active_domains" in count_updates:
        update_data["active_domains"] = count_updates["active_domains"]

    try:
        db.table("runs").update(update_data).eq("id", run_id).execute()
    except Exception as e:
        logger.error(f"Failed to update run stage: {e}")


# ---------------------------------------------------------------------------
# Mock client for when Supabase is not configured
# ---------------------------------------------------------------------------

class MockTable:
    def __init__(self, name: str):
        self._name = name
        self._store: list[dict] = []

    def insert(self, data):
        if isinstance(data, list):
            self._store.extend(data)
        else:
            self._store.append(data)
        return self

    def upsert(self, data, **kwargs):
        return self.insert(data)

    def select(self, cols="*"):
        self._query_result = list(self._store)
        return self

    def eq(self, col, val):
        self._query_result = [r for r in self._query_result if r.get(col) == val]
        return self

    def ilike(self, col, pattern):
        search = pattern.strip("%").lower()
        self._query_result = [r for r in self._query_result if search in str(r.get(col, "")).lower()]
        return self

    def update(self, data):
        self._update_data = data
        return self

    def execute(self):
        return MockResponse(getattr(self, "_query_result", self._store))


class MockResponse:
    def __init__(self, data):
        self.data = data


class MockSupabaseClient:
    """In-memory mock when Supabase credentials aren't configured."""

    def __init__(self):
        self._tables: dict[str, MockTable] = {}
        logger.info("Using MockSupabaseClient (no Supabase credentials)")

    def table(self, name: str) -> MockTable:
        if name not in self._tables:
            self._tables[name] = MockTable(name)
        return self._tables[name]
