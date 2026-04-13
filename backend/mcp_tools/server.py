"""
MCP Server — Exposes all five tools as FastAPI routes at /mcp/ prefix.
Agents call these over HTTP instead of importing tools directly.
"""

from __future__ import annotations
import logging
from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from mcp_tools.tools import (
    fetch_papers,
    extract_entities,
    query_graph,
    fetch_compound,
    detect_conflicts,
)

logger = logging.getLogger("mcp_server")

router = APIRouter(prefix="/mcp", tags=["MCP Tools"])

# Shared DB reference — set by main.py at startup
_db_client = None


def set_db_client(client):
    """Called by main.py to inject the Supabase client."""
    global _db_client
    _db_client = client


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------

class FetchPapersRequest(BaseModel):
    topic: str
    source: str = "semantic_scholar"
    limit: int = 10


class ExtractEntitiesRequest(BaseModel):
    text: str


class QueryGraphRequest(BaseModel):
    entity: str
    run_id: str


class FetchCompoundRequest(BaseModel):
    name: str


class DetectConflictsRequest(BaseModel):
    entity_a: str
    entity_b: str
    run_id: str


# ---------------------------------------------------------------------------
# MCP Tool Endpoints
# ---------------------------------------------------------------------------

@router.post("/fetch_papers")
async def mcp_fetch_papers(req: FetchPapersRequest):
    """MCP Tool: Fetch papers from scientific APIs."""
    logger.info(f"MCP fetch_papers: topic={req.topic}, source={req.source}, limit={req.limit}")
    papers = await fetch_papers(topic=req.topic, source=req.source, limit=req.limit)
    return {"tool": "fetch_papers", "result": papers, "count": len(papers)}


@router.post("/extract_entities")
async def mcp_extract_entities(req: ExtractEntitiesRequest):
    """MCP Tool: Extract biomedical entities and relationships from text."""
    logger.info(f"MCP extract_entities: text_length={len(req.text)}")
    result = await extract_entities(text=req.text)
    return {"tool": "extract_entities", "result": result}


@router.post("/query_graph")
async def mcp_query_graph(req: QueryGraphRequest):
    """MCP Tool: Query the knowledge graph for relationships involving an entity."""
    logger.info(f"MCP query_graph: entity={req.entity}, run_id={req.run_id}")
    rels = await query_graph(entity=req.entity, run_id=req.run_id, db_client=_db_client)
    return {"tool": "query_graph", "result": rels, "count": len(rels)}


@router.post("/fetch_compound")
async def mcp_fetch_compound(req: FetchCompoundRequest):
    """MCP Tool: Fetch compound data from PubChem."""
    logger.info(f"MCP fetch_compound: name={req.name}")
    compound = await fetch_compound(name=req.name)
    return {"tool": "fetch_compound", "result": compound}


@router.post("/detect_conflicts")
async def mcp_detect_conflicts(req: DetectConflictsRequest):
    """MCP Tool: Detect contradictory relationships between two entities."""
    logger.info(f"MCP detect_conflicts: {req.entity_a} vs {req.entity_b}")
    conflicts = await detect_conflicts(
        entity_a=req.entity_a, entity_b=req.entity_b,
        run_id=req.run_id, db_client=_db_client,
    )
    return {"tool": "detect_conflicts", "result": conflicts, "count": len(conflicts)}


@router.get("/status")
async def mcp_status():
    """Health check for MCP tool server."""
    return {
        "status": "ok",
        "tools": [
            "fetch_papers",
            "extract_entities",
            "query_graph",
            "fetch_compound",
            "detect_conflicts",
        ],
    }
