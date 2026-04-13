"""
PaperLink Bio — FastAPI Backend
Complete REST API with A2A agent system, MCP tool layer, and Supabase integration.
"""

from __future__ import annotations
import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Add backend to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

load_dotenv()

from rich.logging import RichHandler

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%X]",
    handlers=[RichHandler(rich_tracebacks=True, show_path=False, markup=True)]
)
logger = logging.getLogger("main")

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
_dispatcher = None
_db = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize Supabase, A2A dispatcher, all agents, and MCP server on startup."""
    global _dispatcher, _db

    logger.info("Initializing PaperLink Bio...")

    # Init Supabase
    from db.supabase_client import get_supabase_client
    _db = get_supabase_client()

    # Init A2A dispatcher with all agents
    from agents import create_dispatcher
    port = os.getenv("BACKEND_PORT", "8000")
    mcp_url = f"http://localhost:{port}"
    _dispatcher = create_dispatcher(_db, mcp_url)
    logger.info(f"Registered agents: {_dispatcher.registered_agents}")

    # Set DB on MCP server
    from mcp_tools.server import set_db_client
    set_db_client(_db)

    logger.info("PaperLink Bio ready!")
    yield

    logger.info("Shutting down...")


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="PaperLink Bio",
    description="Cross-domain scientific discovery engine with A2A agents",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
cors_origin = os.getenv("CORS_ORIGIN", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[cors_origin, "http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount MCP routes
from mcp_tools.server import router as mcp_router
app.include_router(mcp_router)


# ---------------------------------------------------------------------------
# Request/Response Models
# ---------------------------------------------------------------------------

class CreateRunRequest(BaseModel):
    topic: str


class RunResponse(BaseModel):
    id: str
    topic: str
    status: str
    stage: str = ""
    paper_count: int = 0
    triple_count: int = 0
    insight_count: int = 0
    active_domains: list[str] = []


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------

@app.post("/api/runs", response_model=RunResponse)
async def create_run(req: CreateRunRequest, background_tasks: BackgroundTasks):
    """Create a new discovery run and kick off the pipeline."""
    if not req.topic or len(req.topic.strip()) < 3:
        raise HTTPException(status_code=400, detail="Topic must be at least 3 characters")

    # Create run in Supabase
    try:
        result = _db.table("runs").insert({
            "topic": req.topic.strip(),
            "status": "pending",
            "stage": "queued",
        }).execute()

        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create run")

        run_data = result.data[0]
        run_id = run_data["id"]
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to create run: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    # Kick off pipeline in background
    from pipeline import run_pipeline
    background_tasks.add_task(run_pipeline, run_id, req.topic.strip(), _dispatcher, _db)

    return RunResponse(
        id=run_id,
        topic=req.topic.strip(),
        status="pending",
        stage="queued",
    )


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str):
    """Get run status."""
    try:
        result = _db.table("runs").select("*").eq("id", run_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="Run not found")
        return result.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/papers")
async def get_papers(run_id: str):
    """Get all papers for a run."""
    try:
        result = _db.table("papers").select("*").eq("run_id", run_id).execute()
        return {"papers": result.data or [], "count": len(result.data or [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/graph")
async def get_graph(run_id: str):
    """Get all relationships for Cytoscape visualization."""
    try:
        result = _db.table("relationships").select("*").eq("run_id", run_id).execute()
        relationships = result.data or []

        # Build node list from relationships
        nodes: dict[str, dict] = {}
        for rel in relationships:
            for prefix in ["entity_a", "entity_b"]:
                name = rel.get(prefix, "")
                name_type = rel.get(f"{prefix}_type", "")
                if name and name not in nodes:
                    nodes[name] = {
                        "id": name,
                        "label": name,
                        "type": name_type,
                        "domain": rel.get("domain", ""),
                    }

        return {
            "nodes": list(nodes.values()),
            "edges": relationships,
            "node_count": len(nodes),
            "edge_count": len(relationships),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/insights")
async def get_insights(run_id: str):
    """Get all insights for a run."""
    try:
        result = _db.table("insights").select("*").eq("run_id", run_id).execute()
        return {"insights": result.data or [], "count": len(result.data or [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/agent-messages")
async def get_agent_messages(run_id: str):
    """Get all agent messages for the debate panel."""
    try:
        result = _db.table("agent_messages").select("*").eq("run_id", run_id).execute()
        return {"messages": result.data or [], "count": len(result.data or [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/runs/{run_id}/cancel")
async def cancel_run(run_id: str):
    """Cancel a running pipeline."""
    try:
        _db.table("runs").update({"status": "cancelled", "stage": "cancelled"}).eq("id", run_id).execute()
        return {"status": "cancelled"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agents/status")
async def agent_status():
    """Get status of all registered agents."""
    agents = _dispatcher.registered_agents if _dispatcher else []
    return {
        "status": "ok",
        "agents": agents,
        "count": len(agents),
    }


@app.get("/")
async def root():
    return {
        "name": "PaperLink Bio",
        "version": "0.1.0",
        "docs": "/docs",
        "agents": "/api/agents/status",
        "mcp_tools": "/mcp/status",
    }
