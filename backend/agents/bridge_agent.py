"""
CrossDomainBridgeAgent — Finds entities that appear across multiple domains.
Creates cross-domain insights and uses Groq to describe connections.
"""

from __future__ import annotations
import json
import logging
import os
from collections import defaultdict
from typing import Any

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.bridge_agent")


class CrossDomainBridgeAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("bridge_agent", dispatcher, db, mcp_base_url)
        self._groq_calls = 0  # Track to stay under free tier limit

    async def _call_groq(self, prompt: str) -> str:
        """Call Groq LLM for cross-domain description."""
        api_key = os.getenv("GROQ_API_KEY", "")
        if not api_key or self._groq_calls >= 10:
            return "Cross-domain connection identified (Groq API unavailable)"

        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            response = client.chat.completions.create(
                model="llama3-70b-8192",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=200,
            )
            self._groq_calls += 1
            return response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"Groq call failed: {e}")
            return "Cross-domain connection identified (LLM call failed)"

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "find_bridges":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id
        domain_findings = message.payload.get("domain_findings", {})

        await self.log_message(run_id, "finding",
            f" Searching for cross-domain bridges across {len(domain_findings)} domains")

        # Collect all entities by domain
        entity_domains: dict[str, set[str]] = defaultdict(set)
        entity_chains: dict[str, list[dict]] = defaultdict(list)

        for domain, findings in domain_findings.items():
            if isinstance(findings, dict):
                chains = findings.get("chains", [])
            elif isinstance(findings, list):
                chains = findings
            else:
                continue

            for chain in chains:
                for entity in chain.get("entities", []):
                    entity_lower = entity.lower()
                    entity_domains[entity_lower].add(domain)
                    entity_chains[entity_lower].append({**chain, "from_domain": domain})

        # Find entities spanning 2+ domains
        bridge_entities = {
            entity: domains
            for entity, domains in entity_domains.items()
            if len(domains) >= 2
        }

        await self.log_message(run_id, "finding",
            f"Found {len(bridge_entities)} entities spanning multiple domains")

        # Generate cross-domain insights
        insights: list[dict] = []
        for entity, domains in list(bridge_entities.items())[:10]:  # Cap at 10
            domains_list = sorted(domains)
            chains_for_entity = entity_chains.get(entity, [])

            # Compute score: num_domains * avg_confidence
            avg_conf = 0.5
            if chains_for_entity:
                avg_conf = sum(c.get("avg_confidence", 0.5) for c in chains_for_entity) / len(chains_for_entity)
            score = len(domains_list) * avg_conf

            # Build evidence chain
            evidence_chain = []
            for chain in chains_for_entity[:3]:
                for step in chain.get("chain", []):
                    evidence_chain.append({
                        "entity": step.get("entity", ""),
                        "relation": step.get("relation", ""),
                        "target": step.get("target", ""),
                        "domain": chain.get("from_domain", ""),
                    })

            # Get Groq description
            prompt = (
                f"In one sentence, describe the potential scientific significance of '{entity}' "
                f"appearing in both {' and '.join(domains_list)} research contexts. "
                f"Be specific about mechanisms."
            )
            description = await self._call_groq(prompt)

            insight = {
                "run_id": run_id,
                "type": "cross_domain",
                "title": f"{entity.title()} bridges {' ↔ '.join(domains_list)}",
                "mechanism": description,
                "evidence_chain": evidence_chain,
                "domains": domains_list,
                "confidence": round(min(score, 1.0), 3),
                "agent_source": self.name,
            }
            insights.append(insight)

            # Write to Supabase
            try:
                self.db.table("insights").insert(insight).execute()
            except Exception as e:
                logger.error(f"Failed to insert cross-domain insight: {e}")

        # Update insight count
        try:
            current = self.db.table("runs").select("insight_count").eq("id", run_id).execute()
            current_count = (current.data[0].get("insight_count", 0) if current.data else 0)
            self.db.table("runs").update(
                {"insight_count": current_count + len(insights)}
            ).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update insight_count: {e}")

        await self.log_message(run_id, "finding",
            f" Cross-domain analysis complete: {len(insights)} bridge insights generated")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"insights": insights, "bridge_count": len(bridge_entities)},
        )
