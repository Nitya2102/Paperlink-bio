"""
Pipeline — Async pipeline orchestrator for the PaperLink Bio discovery engine.
10-node sequential pipeline with parallel fan-out for domain agents.
Each node sends A2A messages and updates run stage in Supabase.
Insight count is set atomically at completion from the DB, not incrementally by agents.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Any

from a2a.protocol import A2AMessage
from a2a.dispatcher import A2ADispatcher
from db.supabase_client import update_run_stage

logger = logging.getLogger("pipeline")

STAGES = [
    "fetch_papers",
    "extract_entities",
    "build_graph",
    "route_domains",
    "domain_analysis",
    "cross_domain_bridge",
    "detect_contradictions",
    "generate_hypotheses",
    "complete",
]


class PipelineState:
    """Mutable state passed through the pipeline."""
    def __init__(self, run_id: str, topic: str):
        self.run_id = run_id
        self.topic = topic
        self.papers: list[dict] = []
        self.triples: list[dict] = []
        self.active_domains: list[str] = []
        self.domain_findings: dict[str, Any] = {}
        self.cross_domain_chains: list[dict] = []
        self.cross_domain_insights: list[dict] = []
        self.contradictions: list[dict] = []
        self.hypotheses: list[dict] = []
        self.stage: str = ""
        self.errors: list[str] = []


async def run_pipeline(run_id: str, topic: str, dispatcher: A2ADispatcher, db):
    """Execute the full discovery pipeline."""
    state = PipelineState(run_id, topic)

    try:
        db.table("runs").update({"status": "running"}).eq("id", run_id).execute()
    except Exception as e:
        logger.error(f"Failed to update run status: {e}")

    try:
        await _fetch_papers_node(state, dispatcher, db)
        await _extract_entities_node(state, dispatcher, db)
        await _build_graph_node(state, dispatcher, db)
        await _route_domains_node(state, dispatcher, db)
        await _run_domain_agents_node(state, dispatcher, db)
        await _bridge_agent_node(state, dispatcher, db)
        await _contradiction_node(state, dispatcher, db)
        await _hypothesis_node(state, dispatcher, db)
        await _complete_node(state, dispatcher, db)
    except Exception as e:
        logger.exception(f"Pipeline failed at stage '{state.stage}'")
        state.errors.append(str(e))
        try:
            db.table("runs").update(
                {"status": "error", "stage": f"error: {state.stage}"}
            ).eq("id", run_id).execute()
        except Exception:
            pass


async def _update_stage(state: PipelineState, stage: str, db):
    """Update the current pipeline stage."""
    state.stage = stage
    update_run_stage(db, state.run_id, stage)


# ---------------------------------------------------------------------------
# Pipeline Nodes
# ---------------------------------------------------------------------------

async def _fetch_papers_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "fetch_papers", db)
    msg = A2AMessage(
        sender="pipeline",
        recipient="paper_fetcher",
        task="fetch_papers",
        payload={"topic": state.topic, "limit": 10},
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.papers = resp.result.get("papers", [])
    else:
        state.errors.append(f"Paper fetch failed: {resp.error}")


async def _extract_entities_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "extract_entities", db)
    if not state.papers:
        logger.warning("No papers to extract entities from")
        return

    msg = A2AMessage(
        sender="pipeline",
        recipient="entity_extractor",
        task="extract_entities",
        payload={"papers": state.papers},
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.triples = resp.result.get("triples", [])
    else:
        state.errors.append(f"Entity extraction failed: {resp.error}")



async def _build_graph_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "build_graph", db)
    # GraphBuilder now performs entity alias resolution on the DB
    msg = A2AMessage(
        sender="pipeline",
        recipient="graph_builder",
        task="build_graph",
        payload={"triples": state.triples},
        run_id=state.run_id,
    )
    await dispatcher.send(msg)


async def _route_domains_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "route_domains", db)
    msg = A2AMessage(
        sender="pipeline",
        recipient="domain_router",
        task="route_domains",
        payload={"triples": state.triples},
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.active_domains = resp.result.get("active_domains", [])


async def _run_domain_agents_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "domain_analysis", db)
    if not state.active_domains:
        logger.warning("No active domains")
        return

    # Parallel fan-out to all active domain agents (pipeline is sole dispatcher)
    domain_agent_names = [f"{d}_agent" for d in state.active_domains]

    async def _run_domain(agent_name: str) -> tuple[str, Any]:
        msg = A2AMessage(
            sender="pipeline",
            recipient=agent_name,
            task="analyze_domain",
            payload={"triples": state.triples, "run_id": state.run_id},
            run_id=state.run_id,
        )
        resp = await dispatcher.send(msg)
        domain = agent_name.replace("_agent", "")
        if resp.is_success and resp.result:
            return domain, resp.result
        return domain, {"chains": [], "error": resp.error}

    results = await asyncio.gather(
        *[_run_domain(name) for name in domain_agent_names],
        return_exceptions=True,
    )

    for item in results:
        if isinstance(item, Exception):
            state.errors.append(f"Domain agent error: {item}")
            continue
        domain, findings = item
        state.domain_findings[domain] = findings


async def _bridge_agent_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "cross_domain_bridge", db)
    if not state.domain_findings:
        return

    msg = A2AMessage(
        sender="pipeline",
        recipient="bridge_agent",
        task="find_bridges",
        payload={"domain_findings": state.domain_findings},
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.cross_domain_insights = resp.result.get("insights", [])


async def _contradiction_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "detect_contradictions", db)
    msg = A2AMessage(
        sender="pipeline",
        recipient="contradiction_agent",
        task="detect_contradictions",
        payload={"triples": state.triples},
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.contradictions = resp.result.get("contradictions", [])


async def _hypothesis_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "generate_hypotheses", db)

    # Collect chains from all domain findings
    all_chains = []
    for domain, findings in state.domain_findings.items():
        if isinstance(findings, dict):
            for chain in findings.get("chains", []):
                chain["domains"] = chain.get("domains", [domain])
                all_chains.append(chain)

    msg = A2AMessage(
        sender="pipeline",
        recipient="hypothesis_agent",
        task="generate_hypotheses",
        payload={
            "chains": all_chains,
            "insights": state.cross_domain_insights,
        },
        run_id=state.run_id,
    )
    resp = await dispatcher.send(msg)
    if resp.is_success and resp.result:
        state.hypotheses = resp.result.get("hypotheses", [])


async def _complete_node(state: PipelineState, dispatcher: A2ADispatcher, db):
    await _update_stage(state, "complete", db)
    try:
        # Atomic insight count: read from DB once at the end instead of
        # agents incrementing a shared counter (race condition fix).
        result = db.table("insights").select("id").eq("run_id", state.run_id).execute()
        total_insights = len(result.data or [])

        db.table("runs").update({
            "status": "complete",
            "insight_count": total_insights,
        }).eq("id", state.run_id).execute()
    except Exception as e:
        logger.error(f"Failed to mark run complete: {e}")
        try:
            db.table("runs").update({"status": "complete"}).eq("id", state.run_id).execute()
        except Exception:
            pass

    logger.info(
        f"Pipeline complete: {len(state.papers)} papers, {len(state.triples)} triples, "
        f"{len(state.hypotheses)} hypotheses, {len(state.errors)} errors"
    )
