"""
EntityExtractorAgent — Extracts entities and relationships from paper abstracts.
Calls MCP extract_entities, computes evidence scores, writes triples to Supabase.
"""

from __future__ import annotations
import asyncio
import logging
import re
from datetime import datetime
from typing import Any

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.entity_extractor")

# ---------------------------------------------------------------------------
# Journal tier scoring — exact-match sets to avoid "Nature Communications"
# inflating to Tier 1 "Nature".
# ---------------------------------------------------------------------------
_TIER_1_EXACT = {
    "nature", "science", "cell",
    "nature medicine", "nature genetics", "nature neuroscience",
    "nature biotechnology", "nature chemical biology", "nature methods",
    "nature structural and molecular biology",
}
_TIER_2_EXACT = {
    "new england journal of medicine", "nejm", "the lancet", "lancet",
    "jama", "bmj", "annals of internal medicine",
    "nature communications", "science advances",
}
# Tier 3 families — substring match is fine for these open-access publishers
_TIER_3_SUBSTRINGS = ("plos", "frontiers", "bmc", "mdpi", "scientific reports", "open biology")


def _journal_tier_score(journal: str) -> float:
    j = (journal or "").lower().strip()
    if j in _TIER_1_EXACT:
        return 1.0
    if j in _TIER_2_EXACT:
        return 0.8
    if any(t in j for t in _TIER_3_SUBSTRINGS):
        return 0.5
    if "preprint" in j or "arxiv" in j or "biorxiv" in j or "medrxiv" in j:
        return 0.3
    return 0.5  # default: mid-tier


def _recency_score(year: int) -> float:
    """Dynamic recency scoring anchored to (current_year - 1)."""
    if not year or year <= 0:
        return 0.3
    anchor = datetime.now().year - 1   # e.g. 2025 → anchor = 2024
    if year >= anchor:
        return 1.0
    if year >= anchor - 4:
        return 0.9
    return max(0.1, 1.0 - (anchor - year) * 0.05)


# ---------------------------------------------------------------------------
# Entity normalization — canonical aliases for common biomedical entities
# ---------------------------------------------------------------------------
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
    "tnf-alpha": "TNF-α", "tnfa": "TNF-α", "tnf alpha": "TNF-α",
    "ifn-gamma": "IFN-γ", "ifn gamma": "IFN-γ", "interferon gamma": "IFN-γ",
}


def _normalize_entity(name: str) -> str:
    """Return canonical form of an entity name if an alias exists."""
    return _ENTITY_ALIASES.get(name.lower().strip(), name)


class EntityExtractorAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("entity_extractor", dispatcher, db, mcp_base_url)

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "extract_entities":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        papers = message.payload.get("papers", [])
        run_id = message.run_id

        await self.log_message(run_id, "finding",
            f"Starting entity extraction from {len(papers)} papers")

        all_triples: list[dict] = []
        all_entities: list[dict] = []
        seen_triples: set[str] = set()

        semaphore = asyncio.Semaphore(2)

        async def _process_paper(idx: int, paper: dict):
            abstract = paper.get("abstract", "")
            if not abstract or len(abstract.strip()) < 20:
                return None

            async with semaphore:
                try:
                    await self.log_message(run_id, "finding", f"Extracting entities from paper {idx + 1}/{len(papers)}")
                    mcp_result = await self.call_mcp("extract_entities", text=abstract)
                    extraction = mcp_result.get("result") or {}
                except Exception as e:
                    logger.error(f"MCP extract_entities failed for paper {idx}: {e}")
                    return None

            if not extraction:
                return None

            entities = extraction.get("entities", [])
            triples = extraction.get("triples", [])
            
            if triples:
                await self.log_message(run_id, "finding", f"Found {len(triples)} relationships in paper {idx + 1}")

            return {
                "idx": idx,
                "paper": paper,
                "entities": entities,
                "triples": triples
            }

        tasks = []
        for i, p in enumerate(papers):
            tasks.append(_process_paper(i, p))
            await asyncio.sleep(1.0)  # Stagger to ease burst limits

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for res in results:
            if not res or isinstance(res, Exception):
                if isinstance(res, Exception):
                    logger.error(f"Paper processing failed with exception: {res}")
                continue

            paper = res["paper"]
            entities = res["entities"]
            triples = res["triples"]

            # Compute evidence score for each triple
            citation_score = min(paper.get("citation_count", 0) or 0, 100) / 100 * 0.4
            journal_score = _journal_tier_score(paper.get("journal", "")) * 0.3
            recency = _recency_score(paper.get("year", 0)) * 0.1

            for triple in triples:
                # Normalize entity names
                entity_a = _normalize_entity(triple.get("entity_a", ""))
                entity_b = _normalize_entity(triple.get("entity_b", ""))
                relation = triple.get("relation", "")

                nlp_conf = triple.get("confidence", 0.5) * 0.2
                evidence_score = round(citation_score + journal_score + nlp_conf + recency, 3)

                triple_key = (
                    f"{entity_a.lower()}|{relation}|{entity_b.lower()}|{run_id}"
                )
                if triple_key in seen_triples:
                    continue
                seen_triples.add(triple_key)

                record = {
                    "run_id": run_id,
                    "entity_a": entity_a,
                    "entity_a_type": triple.get("entity_a_type", ""),
                    "relation": relation,
                    "entity_b": entity_b,
                    "entity_b_type": triple.get("entity_b_type", ""),
                    "source_paper_id": paper.get("id"),
                    "confidence": triple.get("confidence", 0.5),
                    "evidence_score": evidence_score,
                    "domain": "",  # Will be set by domain agents
                }
                all_triples.append(record)

            # Collect entities (normalized)
            for ent in entities:
                norm_name = _normalize_entity(ent["text"])
                all_entities.append({
                    "run_id": run_id,
                    "name": norm_name,
                    "entity_type": ent.get("label", ""),
                    "domain": "",
                })

        # Batch write triples to Supabase
        if all_triples:
            try:
                batch_size = 50
                for i in range(0, len(all_triples), batch_size):
                    batch = all_triples[i:i + batch_size]
                    self.db.table("relationships").insert(batch).execute()
            except Exception as e:
                logger.error(f"Failed to batch insert triples: {e}")

        # Batch write deduplicated entities
        if all_entities:
            try:
                seen_names: set[str] = set()
                unique_entities: list[dict] = []
                for ent in all_entities:
                    key = ent["name"].lower()
                    if key not in seen_names:
                        seen_names.add(key)
                        unique_entities.append(ent)
                batch_size = 50
                for i in range(0, len(unique_entities), batch_size):
                    batch = unique_entities[i:i + batch_size]
                    self.db.table("entities").insert(batch).execute()
            except Exception as e:
                logger.error(f"Failed to batch insert entities: {e}")

        # Update run triple count
        try:
            self.db.table("runs").update({"triple_count": len(all_triples)}).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update triple_count: {e}")

        await self.log_message(run_id, "finding",
            f"Extraction complete: {len(all_entities)} entities, {len(all_triples)} relationships")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"triples": all_triples, "entities": all_entities,
                    "triple_count": len(all_triples), "entity_count": len(all_entities)},
        )
