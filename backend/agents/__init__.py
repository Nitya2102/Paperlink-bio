"""
Agents Package — Wires up the A2A dispatcher and registers all agents.
"""

from a2a.dispatcher import A2ADispatcher
from agents.paper_fetcher import PaperFetcherAgent
from agents.entity_extractor import EntityExtractorAgent
from agents.graph_builder import GraphBuilderAgent
from agents.domain_router import DomainRouterAgent
from agents.domain_agents import (
    NeurologyAgent, OncologyAgent, PharmacologyAgent,
    GeneticsAgent, ImmunologyAgent, ChemistryAgent,
)
from agents.bridge_agent import CrossDomainBridgeAgent
from agents.contradiction_agent import ContradictionAgent
from agents.hypothesis_agent import HypothesisAgent


def create_dispatcher(db_client, mcp_base_url: str = "http://localhost:8000") -> A2ADispatcher:
    """Create and wire up the A2A dispatcher with all agents."""
    dispatcher = A2ADispatcher(db_client=db_client)

    # Instantiate all agents
    agents = [
        PaperFetcherAgent(dispatcher, db_client, mcp_base_url),
        EntityExtractorAgent(dispatcher, db_client, mcp_base_url),
        GraphBuilderAgent(dispatcher, db_client, mcp_base_url),
        DomainRouterAgent(dispatcher, db_client, mcp_base_url),
        NeurologyAgent(dispatcher, db_client, mcp_base_url),
        OncologyAgent(dispatcher, db_client, mcp_base_url),
        PharmacologyAgent(dispatcher, db_client, mcp_base_url),
        GeneticsAgent(dispatcher, db_client, mcp_base_url),
        ImmunologyAgent(dispatcher, db_client, mcp_base_url),
        ChemistryAgent(dispatcher, db_client, mcp_base_url),
        CrossDomainBridgeAgent(dispatcher, db_client, mcp_base_url),
        ContradictionAgent(dispatcher, db_client, mcp_base_url),
        HypothesisAgent(dispatcher, db_client, mcp_base_url),
    ]

    # Register each agent's handler
    for agent in agents:
        dispatcher.register_agent(agent.name, agent.handle)

    return dispatcher
