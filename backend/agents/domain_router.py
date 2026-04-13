"""
DomainRouterAgent — Scans relationships and activates relevant domain agents.
Uses word-boundary regex matching against domain seed lists to determine relevance.
The router no longer broadcasts to agents directly — the pipeline orchestrates that.
"""

from __future__ import annotations
import logging
import re
from typing import Any

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.domain_router")

DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "neurology": [
        "neuron", "synapse", "dopamine", "tau", "amyloid", "neurodegeneration",
        "blood-brain", "serotonin", "axon", "glia", "brain", "neural", "cortex",
        "hippocampus", "cerebellar", "myelin", "astrocyte", "microglia",
    ],
    "oncology": [
        "tumor", "cancer", "oncogene", "apoptosis", "metastasis", "carcinoma",
        "angiogenesis", "BRCA", "TP53", "malignant", "neoplasm", "melanoma",
        "leukemia", "sarcoma", "glioblastoma", "chemotherapy",
    ],
    "pharmacology": [
        "drug", "inhibitor", "receptor", "agonist", "bioavailability", "ADMET",
        "IC50", "dosing", "pharmacokinetic", "ligand", "antagonist", "efficacy",
        "toxicity", "dose-response", "therapeutic",
    ],
    "genetics": [
        "gene", "SNP", "GWAS", "variant", "expression", "epigenetic",
        "transcription", "allele", "mutation", "locus", "genome", "exome",
        "chromosome", "CRISPR", "knockout",
    ],
    "immunology": [
        "cytokine", "immune", "inflammation", "T-cell", "B-cell", "interferon",
        "checkpoint", "antibody", "autoimmune", "MHC", "interleukin",
        "macrophage", "dendritic", "lymphocyte",
    ],
    "chemistry": [
        "compound", "synthesis", "reaction", "molecular", "spectroscopic",
        "metabolite", "yield", "SAR", "stereochemistry", "catalyst",
        "crystallography", "NMR", "mass spectrometry",
    ],
}

# Pre-compile regex patterns for all domain keywords (word-boundary aware)
_DOMAIN_PATTERNS: dict[str, list[re.Pattern]] = {
    domain: [re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
             for kw in keywords]
    for domain, keywords in DOMAIN_KEYWORDS.items()
}


class DomainRouterAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("domain_router", dispatcher, db, mcp_base_url)

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "route_domains":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id
        triples = message.payload.get("triples", [])

        await self.log_message(run_id, "finding",
            f"Analyzing {len(triples)} relationships for domain routing")

        # Build searchable text from all triples
        text_parts: list[str] = []
        for t in triples:
            text_parts.append(
                f"{t.get('entity_a', '')} {t.get('relation', '')} "
                f"{t.get('entity_b', '')} {t.get('entity_a_type', '')} "
                f"{t.get('entity_b_type', '')}"
            )
        all_text = " ".join(text_parts)

        # Word-boundary regex match count per domain
        domain_scores: dict[str, int] = {}
        for domain, patterns in _DOMAIN_PATTERNS.items():
            count = sum(1 for pat in patterns if pat.search(all_text))
            domain_scores[domain] = count

        # Activate domains with >= 2 keyword matches
        active_domains = [d for d, count in domain_scores.items() if count >= 2]

        # If no domains activate, fall back to top 2 by score
        if not active_domains and domain_scores:
            sorted_domains = sorted(domain_scores.items(), key=lambda x: x[1], reverse=True)
            active_domains = [d for d, c in sorted_domains[:2] if c > 0]

        await self.log_message(run_id, "finding",
            f"Domain routing scores: {domain_scores}")
        await self.log_message(run_id, "finding",
            f"Active domains: {active_domains}")

        # Update run with active domains
        try:
            self.db.table("runs").update(
                {"active_domains": active_domains}
            ).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update active_domains: {e}")

        # NOTE: We do NOT broadcast here. The pipeline orchestrates domain agent
        # dispatch in _run_domain_agents_node() to avoid running agents twice.

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"active_domains": active_domains, "scores": domain_scores},
        )
