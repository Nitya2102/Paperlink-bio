"""
HypothesisAgent — Generates testable scientific hypotheses from cross-domain chains.
Uses Groq Llama3-70B with structured JSON prompts.
"""

from __future__ import annotations
import json
import logging
import os
from typing import Any

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.hypothesis_agent")


class HypothesisAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("hypothesis_agent", dispatcher, db, mcp_base_url)
        self._groq_calls = 0

    async def _generate_hypothesis(self, chain: dict) -> dict | None:
        """Generate a hypothesis from an evidence chain using Groq."""
        api_key = os.getenv("GROQ_API_KEY", "")

        if not api_key or self._groq_calls >= 10:
            # Fallback: generate a basic hypothesis without LLM
            entities = chain.get("entities", [])
            domains = chain.get("domains", []) if isinstance(chain.get("domains"), list) else [chain.get("domain", "")]
            return {
                "title": f"Potential mechanistic link between {' and '.join(entities[:3])}",
                "mechanism": f"Multi-hop evidence chain across {', '.join(domains)} suggests a novel connection.",
                "experimental_validation": "Validate with targeted assays and literature review.",
                "confidence": chain.get("avg_confidence", 0.5),
                "novelty_rationale": f"Connection spans {len(domains)} domains.",
            }

        chain_desc = ""
        for step in chain.get("chain", []):
            chain_desc += f"  {step.get('entity', '?')} --[{step.get('relation', '?')}]--> {step.get('target', '?')}\n"

        prompt = f"""You are a biomedical research scientist. Given this evidence chain:
{chain_desc}
Domains involved: {chain.get('domains', [])}

Generate a formal, testable scientific hypothesis. Respond in JSON only:
{{
  "title": "one sentence hypothesis statement",
  "mechanism": "2-3 sentence mechanistic explanation",
  "experimental_validation": "specific assay or study design to test this",
  "confidence": 0.0-1.0,
  "novelty_rationale": "why this connection is non-obvious"
}}"""

        try:
            from groq import AsyncGroq
            client = AsyncGroq(api_key=api_key)
            response = await client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=400,
            )
            self._groq_calls += 1
            text = response.choices[0].message.content.strip()

            # Parse JSON from response (handle markdown code blocks)
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0].strip()
            elif "```" in text:
                text = text.split("```")[1].split("```")[0].strip()

            try:
                return json.loads(text)
            except json.JSONDecodeError:
                # Try to extract JSON from the text
                start = text.find("{")
                end = text.rfind("}") + 1
                if start >= 0 and end > start:
                    return json.loads(text[start:end])
                return None

        except Exception as e:
            logger.error(f"Groq hypothesis generation failed: {e}")
            # Fallback on error
            entities = chain.get("entities", [])
            domains = chain.get("domains", []) if isinstance(chain.get("domains"), list) else [chain.get("domain", "")]
            return {
                "title": f"Potential mechanistic link between {' and '.join(entities[:3])}",
                "mechanism": f"Multi-hop evidence chain across {', '.join(domains)} suggests a novel connection.",
                "experimental_validation": "Validate with targeted assays and literature review.",
                "confidence": chain.get("avg_confidence", 0.5),
                "novelty_rationale": f"Connection spans {len(domains)} domains.",
            }

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "generate_hypotheses":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id
        cross_domain_chains = message.payload.get("chains", [])
        cross_domain_insights = message.payload.get("insights", [])

        # Combine chains from both sources
        all_chains = cross_domain_chains
        for insight in cross_domain_insights:
            if insight.get("evidence_chain"):
                all_chains.append({
                    "chain": insight["evidence_chain"],
                    "entities": [step.get("entity", "") for step in insight["evidence_chain"]],
                    "domains": insight.get("domains", []),
                    "avg_confidence": insight.get("confidence", 0.5),
                })

        await self.log_message(run_id, "finding",
            f" Generating hypotheses from {len(all_chains)} cross-domain chains")

        hypotheses: list[dict] = []

        for idx, chain in enumerate(all_chains[:10]):  # Cap at 10 hypotheses
            hypothesis = await self._generate_hypothesis(chain)
            if not hypothesis:
                continue

            insight = {
                "run_id": run_id,
                "type": "hypothesis",
                "title": hypothesis.get("title", ""),
                "mechanism": hypothesis.get("mechanism", ""),
                "evidence_chain": chain.get("chain", []),
                "domains": chain.get("domains", []),
                "confidence": hypothesis.get("confidence", 0.5),
                "experimental_validation": hypothesis.get("experimental_validation", ""),
                "agent_source": self.name,
            }
            hypotheses.append(insight)

            # Write to Supabase
            try:
                self.db.table("insights").insert(insight).execute()
            except Exception as e:
                logger.error(f"Failed to insert hypothesis: {e}")

            await self.log_message(run_id, "finding",
                f" Hypothesis {idx + 1}: {hypothesis.get('title', '')[:80]}...")

        # Update insight count
        try:
            current = self.db.table("runs").select("insight_count").eq("id", run_id).execute()
            current_count = (current.data[0].get("insight_count", 0) if current.data else 0)
            self.db.table("runs").update(
                {"insight_count": current_count + len(hypotheses)}
            ).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update insight_count: {e}")

        await self.log_message(run_id, "finding",
            f" Hypothesis generation complete: {len(hypotheses)} hypotheses created")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"hypotheses": hypotheses, "count": len(hypotheses)},
        )
