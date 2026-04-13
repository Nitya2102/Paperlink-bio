"""
ContradictionAgent — Detects conflicting relationships in the knowledge graph.
Uses MCP detect_conflicts and Groq for classification.
Only flags semantically opposing relation pairs (inhibits↔activates, etc.)
Results are deterministic via sorted pair ordering.
"""

from __future__ import annotations
import json
import logging
import os
from typing import Any
from collections import defaultdict
import asyncio

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.contradiction_agent")

# Pairs of relations that are semantically opposing
_OPPOSING_PAIRS: frozenset[frozenset] = frozenset({
    frozenset({"inhibits", "activates"}),
    frozenset({"inhibits", "upregulates"}),
    frozenset({"inhibits", "promotes"}),
    frozenset({"activates", "downregulates"}),
    frozenset({"upregulates", "downregulates"}),
    frozenset({"causes", "prevents"}),
    frozenset({"treats", "causes"}),
    frozenset({"promotes", "suppresses"}),
    frozenset({"associated_with", "not_associated_with"}),
    frozenset({"binds_to", "not_binds_to"}),
})


def _are_opposing(rel1: str, rel2: str) -> bool:
    """Return True if these two relations are semantically conflicting."""
    if rel1 == rel2:
        return False
    pair = frozenset({rel1, rel2})
    if pair in _OPPOSING_PAIRS:
        return True
    # Also flag any "not_X" vs "X" pattern
    if rel1.startswith("not_") and rel1[4:] == rel2:
        return True
    if rel2.startswith("not_") and rel2[4:] == rel1:
        return True
    return False


class ContradictionAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("contradiction_agent", dispatcher, db, mcp_base_url)
        self._groq_calls = 0

    async def _classify_contradiction(
        self, entity_a: str, entity_b: str, rel1: str, rel2: str
    ) -> tuple[str, str]:
        """Use Groq to classify the contradiction type. Returns (type, explanation)."""
        api_key = os.getenv("GROQ_API_KEY", "")
        if not api_key or self._groq_calls >= 8:
            return "unknown", ""

        prompt = (
            f"Given two conflicting findings about {entity_a} and {entity_b}: "
            f"one says '{entity_a} {rel1} {entity_b}' and another says "
            f"'{entity_a} {rel2} {entity_b}'. "
            f"Classify this contradiction as exactly one of: method_difference, "
            f"recency_difference, dosage_difference, or unknown. "
            f"Also give a one-sentence explanation. "
            f'Respond in JSON: {{"type": "...", "explanation": "..."}}'
        )

        try:
            from groq import AsyncGroq
            client = AsyncGroq(api_key=api_key)
            response = await client.chat.completions.create(
                model="llama3-70b-8192",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=150,
            )
            self._groq_calls += 1
            text = response.choices[0].message.content.strip()
            try:
                parsed = json.loads(text)
                return parsed.get("type", "unknown"), parsed.get("explanation", "")
            except json.JSONDecodeError:
                return "unknown", text
        except Exception as e:
            logger.error(f"Groq classification failed: {e}")
            return "unknown", ""

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "detect_contradictions":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id
        triples = message.payload.get("triples", [])

        await self.log_message(run_id, "finding",
            f"Scanning for contradictions among {len(triples)} relationships")

        # Build unique entity pairs — sorted tuples for deterministic ordering
        entity_pairs: set[tuple[str, str]] = set()
        for t in triples:
            a = t.get("entity_a", "").lower()
            b = t.get("entity_b", "").lower()
            if a and b:
                pair = tuple(sorted([a, b]))  # always (alphabetically_first, second)
                entity_pairs.add(pair)

        # Sort pairs for fully deterministic iteration across runs
        sorted_pairs = sorted(entity_pairs)

        await self.log_message(run_id, "finding",
            f"Checking {len(sorted_pairs)} unique entity pairs for semantic conflicts")

        contradictions: list[dict] = []

        async def _check_pair(entity_a: str, entity_b: str) -> list[dict]:
            pair_contradictions = []
            try:
                result = await self.call_mcp("detect_conflicts",
                    entity_a=entity_a, entity_b=entity_b, run_id=run_id)
                conflicts = result.get("result", [])

                if conflicts:
                    for conflict in conflicts:
                        rel1 = conflict.get("relation_1", "")
                        rel2 = conflict.get("relation_2", "")

                        if not _are_opposing(rel1, rel2):
                            continue

                        c_type, explanation = await self._classify_contradiction(
                            entity_a, entity_b, rel1, rel2
                        )

                        insight = {
                            "run_id": run_id,
                            "type": "contradiction",
                            "title": f"Conflicting evidence: {entity_a} ↔ {entity_b}",
                            "mechanism": (
                                f"'{entity_a}' is reported to both '{rel1}' "
                                f"and '{rel2}' '{entity_b}'. {explanation}"
                            ),
                            "evidence_chain": [conflict],
                            "domains": [],
                            "confidence": round(
                                (conflict.get("relation_1_confidence", 0) +
                                 conflict.get("relation_2_confidence", 0)) / 2, 3
                            ),
                            "agent_source": self.name,
                        }
                        pair_contradictions.append(insight)
                        
            except Exception as e:
                logger.error(f"Conflict check failed for {entity_a}/{entity_b}: {e}")
            return pair_contradictions

        # Run conflict checks concurrently
        pairs_to_check = sorted_pairs[:30]
        tasks = [_check_pair(ea, eb) for ea, eb in pairs_to_check]
        results = await asyncio.gather(*tasks)

        for pair_insights in results:
            for insight in pair_insights:
                contradictions.append(insight)
                try:
                    self.db.table("insights").insert(insight).execute()
                except Exception as e:
                    logger.error(f"Failed to insert contradiction: {e}")

        await self.log_message(run_id, "finding",
            f"Checked {len(pairs_to_check)} entity pairs concurrently")

        await self.log_message(run_id, "finding",
            f"Contradiction analysis complete: {len(contradictions)} semantic conflicts found")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"contradictions": contradictions, "count": len(contradictions)},
        )
