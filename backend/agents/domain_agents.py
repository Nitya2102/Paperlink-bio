"""
Domain Agents — Six specialized domain agents that analyze relationships within their domain.
Each identifies 2-hop and 3-hop chains (bidirectional traversal) and adds domain-specific annotations.
"""

from __future__ import annotations
import logging
import re
from typing import Any
from collections import defaultdict

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.domain_agents")

# Domain-specific context annotations
DOMAIN_ANNOTATIONS: dict[str, dict[str, str]] = {
    "neurology": {
        "blood-brain": "Blood-brain barrier permeability is a critical factor for CNS drug delivery",
        "neurodegeneration": "Neurodegeneration involves progressive loss of neuronal structure/function",
        "dopamine": "Dopaminergic pathways are central to motor control and reward systems",
        "tau": "Tau protein aggregation is a hallmark of Alzheimer's and related tauopathies",
        "amyloid": "Amyloid-beta accumulation drives neuroinflammation and synaptic loss",
    },
    "oncology": {
        "metastasis": "Metastatic potential indicates advanced disease and poor prognosis",
        "apoptosis": "Restoration of apoptotic pathways is a key therapeutic strategy",
        "angiogenesis": "Tumor angiogenesis enables growth beyond 1-2mm via new blood vessels",
        "checkpoint": "Immune checkpoint inhibition has revolutionized cancer immunotherapy",
        "resistance": "Drug resistance mechanisms are a major challenge in oncology",
    },
    "pharmacology": {
        "bioavailability": "Oral bioavailability determines clinical dosing feasibility",
        "IC50": "IC50 values below 100nM suggest high potency at the molecular target",
        "ADMET": "ADMET properties determine clinical viability of drug candidates",
        "receptor": "Receptor selectivity profiles determine therapeutic windows",
        "pharmacokinetic": "PK parameters govern dosing frequency and drug exposure",
    },
    "genetics": {
        "CRISPR": "CRISPR-Cas9 editing enables precise genetic modification",
        "GWAS": "GWAS identifies genetic variants associated with disease susceptibility",
        "epigenetic": "Epigenetic modifications can alter gene expression without DNA changes",
        "mutation": "Functional mutations can be drivers or passengers in disease",
        "expression": "Gene expression levels reflect cellular state and disease activity",
    },
    "immunology": {
        "cytokine": "Cytokine storms can cause severe tissue damage in immune responses",
        "checkpoint": "Immune checkpoints prevent autoimmunity but can be co-opted by tumors",
        "autoimmune": "Autoimmune disorders result from loss of self-tolerance",
        "T-cell": "T-cell mediated immunity is crucial for anti-tumor responses",
        "inflammation": "Chronic inflammation is linked to cancer, neurodegeneration, and metabolic disease",
    },
    "chemistry": {
        "SAR": "Structure-activity relationships guide medicinal chemistry optimization",
        "stereochemistry": "Stereochemistry affects binding affinity and biological activity",
        "synthesis": "Synthetic accessibility impacts manufacturing costs and scalability",
        "metabolite": "Active metabolites can contribute to efficacy or toxicity",
        "catalyst": "Catalytic mechanisms enable selective chemical transformations",
    },
}


def _find_chains(triples: list[dict], max_hops: int = 3) -> list[dict]:
    """Find multi-hop chains via bidirectional traversal of the relationship graph."""
    # Build both forward (outgoing) and reverse adjacency to discover chains in both directions
    outgoing: dict[str, list[dict]] = defaultdict(list)

    for t in triples:
        key_a = t.get("entity_a", "").lower()
        key_b = t.get("entity_b", "").lower()
        # Forward edge A → B
        outgoing[key_a].append(t)
        # Synthetic reverse edge B → A (marked with "~" prefix)
        rev_t = {
            **t,
            "entity_a": t.get("entity_b", ""),
            "entity_b": t.get("entity_a", ""),
            "relation": f"~{t.get('relation', '')}",
        }
        outgoing[key_b].append(rev_t)

    chains: list[dict] = []
    seen_chains: set[str] = set()

    for start_triple in triples:
        # 2-hop: A→B→C  (or A←B→C via reversed edge)
        start_entity = start_triple.get("entity_b", "").lower()
        for next_triple in outgoing.get(start_entity, []):
            end_entity_b = next_triple.get("entity_b", "").lower()
            if end_entity_b == start_triple.get("entity_a", "").lower():
                continue  # Skip A→B→A loops

            chain_key = (
                f"{start_triple.get('entity_a')}→{start_triple.get('entity_b')}"
                f"→{next_triple.get('entity_b')}"
            )
            if chain_key not in seen_chains:
                seen_chains.add(chain_key)
                chain = {
                    "chain": [
                        {"entity": start_triple.get("entity_a"), "relation": start_triple.get("relation"),
                         "target": start_triple.get("entity_b")},
                        {"entity": start_triple.get("entity_b"), "relation": next_triple.get("relation"),
                         "target": next_triple.get("entity_b")},
                    ],
                    "hop_count": 2,
                    "entities": [start_triple.get("entity_a"), start_triple.get("entity_b"),
                                next_triple.get("entity_b")],
                    "avg_confidence": (
                        start_triple.get("confidence", 0) + next_triple.get("confidence", 0)
                    ) / 2,
                }
                chains.append(chain)

                # 3-hop: A→B→C→D
                if max_hops >= 3:
                    third_entity = next_triple.get("entity_b", "").lower()
                    for third_triple in outgoing.get(third_entity, [])[:3]:  # Limit fan-out
                        end_entity = third_triple.get("entity_b", "").lower()
                        if end_entity in (start_triple.get("entity_a", "").lower(), start_entity):
                            continue  # Skip loops back to start
                        chain_key_3 = f"{chain_key}→{third_triple.get('entity_b')}"
                        if chain_key_3 not in seen_chains:
                            seen_chains.add(chain_key_3)
                            chain3 = {
                                "chain": chain["chain"] + [
                                    {"entity": next_triple.get("entity_b"),
                                     "relation": third_triple.get("relation"),
                                     "target": third_triple.get("entity_b")},
                                ],
                                "hop_count": 3,
                                "entities": chain["entities"] + [third_triple.get("entity_b")],
                                "avg_confidence": (
                                    start_triple.get("confidence", 0) +
                                    next_triple.get("confidence", 0) +
                                    third_triple.get("confidence", 0)
                                ) / 3,
                            }
                            chains.append(chain3)

    # Sort by hop count (longer = more interesting) then confidence
    chains.sort(key=lambda c: (c["hop_count"], c["avg_confidence"]), reverse=True)
    return chains[:20]  # Top 20


class BaseDomainAgent(BaseAgent):
    """Base class for all domain-specific agents."""
    domain: str = ""
    keywords: list[str] = []

    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__(f"{self.domain}_agent", dispatcher, db, mcp_base_url)
        # Pre-compile word-boundary patterns for this domain's keywords
        self._kw_patterns: list[re.Pattern] = [
            re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in self.keywords
        ]

    def _filter_to_domain(self, triples: list[dict]) -> list[dict]:
        """Filter triples relevant to this domain using word-boundary regex."""
        relevant = []
        for t in triples:
            text = (
                f"{t.get('entity_a', '')} {t.get('relation', '')} "
                f"{t.get('entity_b', '')} {t.get('entity_a_type', '')} "
                f"{t.get('entity_b_type', '')}"
            )
            if any(pat.search(text) for pat in self._kw_patterns):
                relevant.append(t)
        return relevant

    def _annotate(self, chains: list[dict]) -> list[dict]:
        """Add domain-specific context annotations."""
        annotations = DOMAIN_ANNOTATIONS.get(self.domain, {})
        for chain in chains:
            notes = []
            for entity in chain.get("entities", []):
                for keyword, note in annotations.items():
                    if keyword.lower() in (entity or "").lower():
                        notes.append(note)
                        break
            chain["domain"] = self.domain
            chain["annotations"] = notes[:3]  # Max 3 per chain
        return chains

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "analyze_domain":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        run_id = message.run_id
        triples = message.payload.get("triples", [])

        await self.log_message(run_id, "finding",
            f"[{self.domain.upper()}] Analyzing {len(triples)} relationships")

        # Filter to domain using word-boundary regex
        domain_triples = self._filter_to_domain(triples)
        await self.log_message(run_id, "finding",
            f"[{self.domain.upper()}] Found {len(domain_triples)} domain-relevant relationships")

        # Batch-tag domain on relationships (single query, not N+1)
        ids_to_tag = [t["id"] for t in domain_triples if t.get("id")]
        if ids_to_tag:
            try:
                batch_size = 100
                for i in range(0, len(ids_to_tag), batch_size):
                    batch_ids = ids_to_tag[i:i + batch_size]
                    self.db.table("relationships").update(
                        {"domain": self.domain}
                    ).in_("id", batch_ids).execute()
            except Exception as e:
                logger.error(f"[{self.domain}] Failed to batch-tag relationships: {e}")

        # Find bidirectional chains
        chains = _find_chains(domain_triples)
        chains = self._annotate(chains)

        await self.log_message(run_id, "finding",
            f"[{self.domain.upper()}] Discovered {len(chains)} evidence chains "
            f"({sum(1 for c in chains if c['hop_count'] >= 3)} are 3+ hops)")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"domain": self.domain, "chains": chains,
                    "triple_count": len(domain_triples)},
        )


# ---------------------------------------------------------------------------
# Concrete domain agents
# ---------------------------------------------------------------------------

class NeurologyAgent(BaseDomainAgent):
    domain = "neurology"
    keywords = [
        "neuron", "synapse", "dopamine", "tau", "amyloid", "neurodegeneration",
        "blood-brain", "serotonin", "axon", "glia", "brain", "neural", "cortex",
    ]


class OncologyAgent(BaseDomainAgent):
    domain = "oncology"
    keywords = [
        "tumor", "cancer", "oncogene", "apoptosis", "metastasis", "carcinoma",
        "angiogenesis", "BRCA", "TP53", "malignant", "melanoma", "leukemia",
    ]


class PharmacologyAgent(BaseDomainAgent):
    domain = "pharmacology"
    keywords = [
        "drug", "inhibitor", "receptor", "agonist", "bioavailability", "ADMET",
        "IC50", "dosing", "pharmacokinetic", "ligand", "antagonist",
    ]


class GeneticsAgent(BaseDomainAgent):
    domain = "genetics"
    keywords = [
        "gene", "SNP", "GWAS", "variant", "expression", "epigenetic",
        "transcription", "allele", "mutation", "locus", "CRISPR",
    ]


class ImmunologyAgent(BaseDomainAgent):
    domain = "immunology"
    keywords = [
        "cytokine", "immune", "inflammation", "T-cell", "B-cell", "interferon",
        "checkpoint", "antibody", "autoimmune", "MHC",
    ]


class ChemistryAgent(BaseDomainAgent):
    domain = "chemistry"
    keywords = [
        "compound", "synthesis", "reaction", "molecular", "spectroscopic",
        "metabolite", "yield", "SAR", "stereochemistry", "catalyst",
    ]
