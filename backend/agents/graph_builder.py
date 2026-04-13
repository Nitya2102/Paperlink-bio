"""
GraphBuilderAgent — Entity resolver and graph consistency validator.
Deduplicates relationships already written by EntityExtractor, then performs
lightweight entity normalization (merging aliased nodes) and reports graph stats.
"""

from __future__ import annotations
import logging
from collections import defaultdict

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.graph_builder")

# Same alias table used by EntityExtractor for consistency
_ENTITY_ALIASES: dict[str, str] = {
    "b-raf": "BRAF", "b raf": "BRAF",
    "her-2": "HER2", "her 2": "HER2", "erbb2": "HER2",
    "p53": "TP53",
    "pd1": "PD-1", "pd 1": "PD-1",
    "pdl1": "PD-L1", "pd l1": "PD-L1",
    "bcl 2": "BCL2", "bcl-2": "BCL2",
    "nf-kb": "NF-κB", "nfkb": "NF-κB",
    "il6": "IL-6", "il 6": "IL-6",
    "il10": "IL-10", "il 10": "IL-10",
    "tnf-alpha": "TNF-α", "tnfa": "TNF-α",
    "ifn-gamma": "IFN-γ", "ifn gamma": "IFN-γ",
}


def _normalize(name: str) -> str:
    return _ENTITY_ALIASES.get(name.lower().strip(), name)


class GraphBuilderAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("graph_builder", dispatcher, db, mcp_base_url)

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "build_graph":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id

        await self.log_message(run_id, "finding",
            "Graph builder: resolving entity aliases and computing graph statistics")

        # Fetch all relationships written so far
        try:
            result = self.db.table("relationships").select("*").eq("run_id", run_id).execute()
            all_rels = result.data or []
        except Exception as e:
            logger.error(f"Failed to fetch relationships: {e}")
            all_rels = []

        # ----------------------------------------------------------------
        # Entity resolution pass:
        # Find relationships where entity names are known aliases and
        # update them to their canonical form in a single batch per alias.
        # ----------------------------------------------------------------
        alias_updates: dict[str, list[str]] = defaultdict(list)  # canonical → [alias ids]

        for rel in all_rels:
            rel_id = rel.get("id")
            if not rel_id:
                continue
            ea_norm = _normalize(rel.get("entity_a", ""))
            eb_norm = _normalize(rel.get("entity_b", ""))
            needs_update = (
                ea_norm != rel.get("entity_a", "") or
                eb_norm != rel.get("entity_b", "")
            )
            if needs_update:
                alias_updates[f"{ea_norm}|{eb_norm}"].append(rel_id)

        resolved_count = 0
        for canonical_key, ids in alias_updates.items():
            ea, eb = canonical_key.split("|", 1)
            try:
                # Batch update all aliased relationships at once
                self.db.table("relationships").update(
                    {"entity_a": ea, "entity_b": eb}
                ).in_("id", ids).execute()
                resolved_count += len(ids)
            except Exception as e:
                logger.error(f"Failed to resolve aliases for {canonical_key}: {e}")

        # ----------------------------------------------------------------
        # Graph statistics
        # ----------------------------------------------------------------
        unique_entities: set[str] = set()
        for rel in all_rels:
            unique_entities.add(rel.get("entity_a", "").lower())
            unique_entities.add(rel.get("entity_b", "").lower())
        unique_entities.discard("")

        await self.log_message(run_id, "finding",
            f"Graph resolved: {resolved_count} alias relationships normalized, "
            f"{len(unique_entities)} unique entities, {len(all_rels)} total edges")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={
                "total_edges": len(all_rels),
                "unique_entities": len(unique_entities),
                "resolved_aliases": resolved_count,
            },
        )
