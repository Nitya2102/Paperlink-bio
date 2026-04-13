"""
MCP Tools — Five core tools for the PaperLink Bio discovery engine.
Each tool is an async function that agents call via HTTP through the MCP server.

Tools:
  1. fetch_papers     — Multi-source paper retrieval
  2. extract_entities — NER + relation extraction from text
  3. query_graph      — Query the knowledge graph in Supabase
  4. fetch_compound   — PubChem compound data retrieval
  5. detect_conflicts — Find contradictory relationships
"""

from __future__ import annotations
import asyncio
import logging
import os
import re
from typing import Any

import httpx

logger = logging.getLogger("mcp_tools")

# ---------------------------------------------------------------------------
# Shared HTTP client (reused across calls)
# ---------------------------------------------------------------------------
_http_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=30.0)
    return _http_client


# ============================================================================
# TOOL 1: fetch_papers
# ============================================================================

async def fetch_papers(topic: str, source: str = "semantic_scholar", limit: int = 10) -> list[dict]:
    """
    Fetch papers from a scientific API source.
    Sources: semantic_scholar, europe_pmc, pubmed, crossref
    Returns normalized paper dicts.
    """
    client = _get_client()
    try:
        if source == "semantic_scholar":
            return await _fetch_semantic_scholar(client, topic, limit)
        elif source == "europe_pmc":
            return await _fetch_europe_pmc(client, topic, limit)
        elif source == "pubmed":
            return await _fetch_pubmed(client, topic, limit)
        elif source == "crossref":
            return await _fetch_crossref(client, topic, limit)
        else:
            logger.warning(f"Unknown source: {source}, falling back to semantic_scholar")
            return await _fetch_semantic_scholar(client, topic, limit)
    except Exception as e:
        logger.error(f"fetch_papers({source}) failed: {e}")
        return []


async def _fetch_semantic_scholar(client: httpx.AsyncClient, topic: str, limit: int) -> list[dict]:
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": topic,
        "limit": min(limit, 100),
        "fields": "title,abstract,year,citationCount,externalIds,journal,authors",
    }
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    data = resp.json()
    papers = []
    for p in data.get("data", []):
        doi = None
        ext_ids = p.get("externalIds") or {}
        if isinstance(ext_ids, dict):
            doi = ext_ids.get("DOI")
        journal_info = p.get("journal") or {}
        journal_name = journal_info.get("name", "") if isinstance(journal_info, dict) else str(journal_info)
        authors_list = []
        for a in (p.get("authors") or []):
            if isinstance(a, dict):
                authors_list.append(a.get("name", ""))
            else:
                authors_list.append(str(a))
        papers.append({
            "doi": doi,
            "title": p.get("title", ""),
            "abstract": p.get("abstract", ""),
            "authors": authors_list,
            "journal": journal_name,
            "year": p.get("year"),
            "citation_count": p.get("citationCount", 0) or 0,
            "source": "semantic_scholar",
            "url": f"https://doi.org/{doi}" if doi else "",
        })
    return papers


async def _fetch_europe_pmc(client: httpx.AsyncClient, topic: str, limit: int) -> list[dict]:
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {"query": topic, "format": "json", "pageSize": min(limit, 25)}
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    data = resp.json()
    papers = []
    for r in data.get("resultList", {}).get("result", []):
        papers.append({
            "doi": r.get("doi", ""),
            "title": r.get("title", ""),
            "abstract": r.get("abstractText", ""),
            "authors": [a.get("fullName", "") for a in (r.get("authorList", {}).get("author", []) if isinstance(r.get("authorList"), dict) else [])],
            "journal": r.get("journalTitle", ""),
            "year": int(r.get("pubYear", 0) or 0),
            "citation_count": int(r.get("citedByCount", 0) or 0),
            "source": "europe_pmc",
            "url": f"https://doi.org/{r.get('doi')}" if r.get("doi") else "",
        })
    return papers


async def _fetch_pubmed(client: httpx.AsyncClient, topic: str, limit: int) -> list[dict]:
    ncbi_key = os.getenv("NCBI_API_KEY", "")
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    # Step 1: E-search
    search_params: dict[str, Any] = {
        "db": "pubmed", "term": topic, "retmode": "json",
        "retmax": min(limit, 20), "sort": "relevance",
    }
    if ncbi_key:
        search_params["api_key"] = ncbi_key

    resp = await client.get(f"{base}/esearch.fcgi", params=search_params)
    resp.raise_for_status()
    ids = resp.json().get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []

    # Rate limit for free tier
    await asyncio.sleep(0.35)

    # Step 2: E-fetch
    fetch_params: dict[str, Any] = {
        "db": "pubmed", "id": ",".join(ids), "retmode": "xml", "rettype": "abstract",
    }
    if ncbi_key:
        fetch_params["api_key"] = ncbi_key

    resp = await client.get(f"{base}/efetch.fcgi", params=fetch_params)
    resp.raise_for_status()
    xml_text = resp.text

    # Simple XML parsing without lxml dependency
    papers = []
    articles = xml_text.split("<PubmedArticle>")[1:]
    for article in articles:
        title = _xml_extract(article, "ArticleTitle")
        abstract = _xml_extract(article, "AbstractText")
        year_str = _xml_extract(article, "Year")
        journal = _xml_extract(article, "Title")  # Journal title
        doi_match = re.search(r'<ArticleId IdType="doi">([^<]+)</ArticleId>', article)
        doi = doi_match.group(1) if doi_match else ""
        # Extract authors
        authors = re.findall(r"<LastName>([^<]+)</LastName>\s*<ForeName>([^<]+)</ForeName>", article)
        author_names = [f"{fn} {ln}" for ln, fn in authors]
        papers.append({
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "authors": author_names,
            "journal": journal,
            "year": int(year_str) if year_str.isdigit() else 0,
            "citation_count": 0,  # PubMed doesn't provide citation counts directly
            "source": "pubmed",
            "url": f"https://doi.org/{doi}" if doi else "",
        })
    return papers


async def _fetch_crossref(client: httpx.AsyncClient, topic: str, limit: int) -> list[dict]:
    url = "https://api.crossref.org/works"
    params = {"query": topic, "rows": min(limit, 20)}
    headers = {"User-Agent": "PaperLinkBio/0.1 (mailto:demo@paperlink.bio)"}
    resp = await client.get(url, params=params, headers=headers)
    resp.raise_for_status()
    items = resp.json().get("message", {}).get("items", [])
    papers = []
    for item in items:
        title_list = item.get("title", [])
        title = title_list[0] if title_list else ""
        abstract = item.get("abstract", "")
        # Clean HTML from abstract
        abstract = re.sub(r"<[^>]+>", "", abstract)
        authors = []
        for a in item.get("author", []):
            name = f"{a.get('given', '')} {a.get('family', '')}".strip()
            if name:
                authors.append(name)
        container = item.get("container-title", [])
        journal = container[0] if container else ""
        year = 0
        published = item.get("published-print") or item.get("published-online") or {}
        date_parts = published.get("date-parts", [[]])
        if date_parts and date_parts[0]:
            year = date_parts[0][0] or 0
        papers.append({
            "doi": item.get("DOI", ""),
            "title": title,
            "abstract": abstract,
            "authors": authors,
            "journal": journal,
            "year": year,
            "citation_count": item.get("is-referenced-by-count", 0),
            "source": "crossref",
            "url": f"https://doi.org/{item.get('DOI')}" if item.get("DOI") else "",
        })
    return papers


def _xml_extract(xml: str, tag: str) -> str:
    """Extract text content from an XML tag (simple, no lxml needed)."""
    match = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", xml, re.DOTALL)
    return match.group(1).strip() if match else ""


# ============================================================================
# TOOL 2: extract_entities
# ============================================================================

# Biomedical entity patterns for lightweight NER
_ENTITY_PATTERNS: dict[str, list[str]] = {
    "drug": [
        r"\b\w+(?:zumab|ximab|mab|tinib|nib|cillin|cycline|statin|azole|vir|pril|olol|sartan|fenac)\b",
        r"\b(?:aspirin|ibuprofen|metformin|doxorubicin|paclitaxel|cisplatin|tamoxifen)\b",
        r"\b(?:vemurafenib|dabrafenib|sorafenib|pembrolizumab|nivolumab|trastuzumab)\b",
    ],
    "protein": [
        r"\b(?:BRAF|EGFR|HER2|VEGF|KRAS|NRAS|MEK|ERK|AKT|mTOR|PI3K|RAF|RAS)\b",
        r"\b(?:p53|TP53|BCL2|BCL-2|BRCA1|BRCA2|PD-1|PD-L1|CTLA-4|CD\d+)\b",
        r"\b(?:TNF|IL-\d+|IFN-[αβγ]|NF-κB|JAK|STAT|MAPK|Wnt|Notch|Hedgehog)\b",
        r"\b(?:insulin|albumin|hemoglobin|collagen|elastin|fibronectin|actin|tubulin)\b",
        r"\b(?:dopamine|serotonin|GABA|glutamate|acetylcholine|norepinephrine)\b",
    ],
    "disease": [
        r"\b(?:cancer|carcinoma|melanoma|leukemia|lymphoma|sarcoma|glioma|glioblastoma)\b",
        r"\b(?:Alzheimer|Parkinson|Huntington|ALS|dementia|neurodegeneration)\b",
        r"\b(?:diabetes|hypertension|asthma|arthritis|lupus|sclerosis)\b",
        r"\b(?:tumor|tumour|neoplasm|malignancy|metastasis|metastatic)\b",
    ],
    "gene": [
        r"\b[A-Z][A-Z0-9]{2,6}\b(?=\s+(?:gene|expression|mutation|variant|polymorphism))",
        r"\b(?:BRCA1|BRCA2|TP53|KRAS|BRAF|EGFR|HER2|ALK|ROS1|MET|RET)\b",
        r"\b(?:CRISPR|Cas9|sgRNA|gRNA|siRNA|miRNA|mRNA|shRNA|lncRNA)\b",
    ],
    "compound": [
        r"\b(?:glucose|ATP|ADP|NADH|FADH2|CoA|acetyl-CoA)\b",
        r"\b(?:methanol|ethanol|benzene|toluene|phenol|acetone)\b",
    ],
    "pathway": [
        r"\b(?:MAPK|PI3K/AKT|Wnt/β-catenin|Notch|Hedgehog|JAK/STAT|NF-κB)\s*(?:signaling|pathway|cascade)?\b",
        r"\b(?:apoptosis|autophagy|angiogenesis|glycolysis|oxidative phosphorylation)\b",
        r"\b(?:cell cycle|DNA repair|immune response|inflammatory response)\b",
    ],
}

_RELATION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("inhibits", re.compile(r"(?:inhibit|block|suppress|reduce|attenuate|antagonize|downregulate)", re.I)),
    ("activates", re.compile(r"(?:activate|stimulate|enhance|upregulate|promote|induce|agonize)", re.I)),
    ("treats", re.compile(r"(?:treat|therapy|therapeutic|ameliorate|alleviate|cure)", re.I)),
    ("causes", re.compile(r"(?:cause|lead to|result in|induce|trigger|elicit)", re.I)),
    ("associated_with", re.compile(r"(?:associate|correlate|link|relate|implicate|involve)", re.I)),
    ("binds_to", re.compile(r"(?:bind|interact|dock|complex|affinity|ligand)", re.I)),
    ("regulates", re.compile(r"(?:regulate|modulate|control|mediate|orchestrate)", re.I)),
    ("expressed_in", re.compile(r"(?:express|localize|found in|present in|detected in)", re.I)),
    ("mutated_in", re.compile(r"(?:mutate|variant|polymorphism|SNP|deletion|insertion|alteration)", re.I)),
    ("targets", re.compile(r"(?:target|direct|specific|selective)", re.I)),
]

# Negation cue pattern — checks for explicit negation within the entity segment
_NEGATION_CUES: re.Pattern = re.compile(
    r'\b(?:not|no|neither|nor|without|fail(?:ed|s|ing)?|unable|'
    r'lack(?:s|ed|ing)?|absent|prevent(?:s|ed|ing)?|'
    r'could not|did not|does not|do not|cannot|'
    r'ineffective|ineffectual|insufficient)\b',
    re.IGNORECASE,
)

# Entity alias normalization — canonicalize common biomedical name variants
_NER_ENTITY_ALIASES: dict[str, str] = {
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


def _normalize_ner_entity(name: str) -> str:
    """Return canonical biomedical form of entity name if a known alias exists."""
    return _NER_ENTITY_ALIASES.get(name.lower().strip(), name)


async def extract_entities(text: str) -> dict:
    """
    Extract biomedical entities and relationships from text.
    Uses Groq LLM for high-accuracy JSON extraction, falls back to 
    regex-based NER if no API key or error occurs.
    Includes negation detection and entity alias normalization.
    Returns {entities: [...], triples: [...]}.
    """
    if not text or len(text.strip()) < 10:
        return {"entities": [], "triples": []}

    api_key = os.getenv("GROQ_API_KEY", "")
    
    # --- PRIMARY: Groq LLM Extraction ---
    if api_key:
        prompt = f"""Extract biomedical entities and relationships from the following abstract.
Return ONLY valid JSON in this exact format. Do not use markdown blocks.
{{
  "entities": [
    {{"text": "EntityName", "label": "drug|protein|disease|gene|compound|pathway", "start": 0, "end": 0}}
  ],
  "triples": [
    {{"entity_a": "Entity1", "entity_a_type": "type1", "relation": "associated_with|inhibits|not_inhibits|activates|treats|causes|binds_to|regulates", "entity_b": "Entity2", "entity_b_type": "type2", "confidence": 0.9}}
  ]
}}
Instructions:
- Only extract real biological/chemical entities (ignore generic words like "many", "all", "results").
- If the relationship is explicitly stated as negative/prevented, use a "not_" prefix (e.g., "not_inhibits").
- Return empty lists if nothing is found.

Abstract:
{text}
"""
        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=600,
                response_format={"type": "json_object"}
            )
            
            res_text = response.choices[0].message.content.strip()
            parsed = json.loads(res_text)
            
            entities = parsed.get("entities", [])
            triples = parsed.get("triples", [])
            
            # Application of canonical normalization
            for ent in entities:
                ent["text"] = _normalize_ner_entity(ent.get("text", ""))
            
            for rel in triples:
                rel["entity_a"] = _normalize_ner_entity(rel.get("entity_a", ""))
                rel["entity_b"] = _normalize_ner_entity(rel.get("entity_b", ""))
            
            # Brief check to ensure lists are returned
            if isinstance(entities, list) and isinstance(triples, list):
                return {"entities": entities, "triples": triples}
                
        except Exception as e:
            logger.error(f"Groq LLM NER extraction failed, falling back to regex: {e}")

    # --- FALLBACK: Regex Implementation ---
    # Extract entities with normalization
    entities: list[dict] = []
    seen_entities: set[str] = set()

    for entity_type, patterns in _ENTITY_PATTERNS.items():
        for pattern in patterns:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                raw_name = match.group(0).strip()
                name = _normalize_ner_entity(raw_name)  # canonical form
                key = name.lower()
                # Ignore short words or obvious generic false positives
                if key not in seen_entities and len(name) > 2 and key not in {"many", "few", "all", "some"}:
                    seen_entities.add(key)
                    entities.append({
                        "text": name,
                        "label": entity_type,
                        "start": match.start(),
                        "end": match.end(),
                    })

    # Extract relationships via co-occurrence + relation patterns
    triples: list[dict] = []
    seen_triples: set[str] = set()

    # Split text into sentences
    sentences = re.split(r'[.!?]\s+', text)

    for sentence in sentences:
        # Find entities in this sentence (normalized)
        sent_entities = []
        for entity_type, patterns in _ENTITY_PATTERNS.items():
            for pattern in patterns:
                for match in re.finditer(pattern, sentence, re.IGNORECASE):
                    raw = match.group(0).strip()
                    sent_entities.append({
                        "text": _normalize_ner_entity(raw),
                        "type": entity_type,
                        "pos": match.start(),
                    })

        # For each pair of entities in the sentence, find relation
        for i, ent_a in enumerate(sent_entities):
            for ent_b in sent_entities[i + 1:]:
                if ent_a["text"].lower() == ent_b["text"].lower() or len(ent_a["text"]) <= 2 or len(ent_b["text"]) <= 2:
                    continue

                # Extract the text segment between / around the two entities
                pos_start = min(ent_a["pos"], ent_b["pos"])
                pos_end = max(ent_a["pos"], ent_b["pos"]) + len(ent_b["text"])
                segment = sentence[pos_start:pos_end]

                # ── Negation detection ─────────────────────────────────────
                # Also check a small context window before the first entity
                context_start = max(0, pos_start - 40)
                context = sentence[context_start:pos_end]
                negated = bool(_NEGATION_CUES.search(context))

                # ── Relation selection ──────────────────────────────────────
                best_relation = "associated_with"
                best_score = 0.3

                for rel_name, rel_pattern in _RELATION_PATTERNS:
                    if rel_pattern.search(segment):
                        best_relation = rel_name
                        best_score = 0.7
                        break

                # Apply negation: prefix relation and lower confidence
                if negated:
                    best_relation = f"not_{best_relation}"
                    best_score = min(best_score, 0.3)

                triple_key = f"{ent_a['text'].lower()}|{best_relation}|{ent_b['text'].lower()}"
                if triple_key not in seen_triples:
                    seen_triples.add(triple_key)
                    triples.append({
                        "entity_a": ent_a["text"],
                        "entity_a_type": ent_a["type"],
                        "relation": best_relation,
                        "entity_b": ent_b["text"],
                        "entity_b_type": ent_b["type"],
                        "confidence": best_score,
                    })

    return {"entities": entities, "triples": triples}


# ============================================================================
# TOOL 3: query_graph
# ============================================================================

async def query_graph(entity: str, run_id: str, db_client=None) -> list[dict]:
    """
    Query the knowledge graph for all relationships involving an entity.
    """
    if not db_client:
        return []

    try:
        result_a = db_client.table("relationships") \
            .select("*") \
            .eq("run_id", run_id) \
            .ilike("entity_a", f"%{entity}%") \
            .execute()

        result_b = db_client.table("relationships") \
            .select("*") \
            .eq("run_id", run_id) \
            .ilike("entity_b", f"%{entity}%") \
            .execute()

        all_rels = (result_a.data or []) + (result_b.data or [])
        # Deduplicate by id
        seen_ids: set[str] = set()
        unique: list[dict] = []
        for r in all_rels:
            rid = r.get("id", "")
            if rid not in seen_ids:
                seen_ids.add(rid)
                unique.append(r)
        return unique
    except Exception as e:
        logger.error(f"query_graph failed: {e}")
        return []


# ============================================================================
# TOOL 4: fetch_compound
# ============================================================================

async def fetch_compound(name: str) -> dict:
    """
    Fetch compound data from PubChem.
    Returns structured compound info including properties and bioactivity.
    """
    client = _get_client()
    result: dict[str, Any] = {"name": name, "found": False}

    try:
        # Get compound properties
        url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/JSON"
        resp = await client.get(url)
        if resp.status_code != 200:
            return result

        data = resp.json()
        compounds = data.get("PC_Compounds", [])
        if not compounds:
            return result

        compound = compounds[0]
        cid = compound.get("id", {}).get("id", {}).get("cid", 0)
        result["cid"] = cid
        result["found"] = True

        # Parse properties
        props = compound.get("props", [])
        for prop in props:
            urn = prop.get("urn", {})
            label = urn.get("label", "")
            value = prop.get("value", {})
            val = value.get("sval", value.get("fval", value.get("ival", "")))

            if label == "Molecular Formula":
                result["molecular_formula"] = val
            elif label == "Molecular Weight":
                result["molecular_weight"] = val
            elif label == "IUPAC Name" and urn.get("name") == "Preferred":
                result["iupac_name"] = val
            elif label == "XLogP3":
                result["xlogp"] = val
            elif label == "Hydrogen Bond Donor":
                result["h_bond_donors"] = val
            elif label == "Hydrogen Bond Acceptor":
                result["h_bond_acceptors"] = val

        # Bioactivity summary (with rate limiting)
        await asyncio.sleep(0.3)
        try:
            bio_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/assaysummary/JSON"
            bio_resp = await client.get(bio_url, timeout=10.0)
            if bio_resp.status_code == 200:
                bio_data = bio_resp.json()
                table = bio_data.get("Table", {})
                columns = table.get("Columns", {}).get("Column", [])
                rows = table.get("Row", [])
                result["bioactivity_count"] = len(rows)
                # Summarize: count active vs inactive
                active_count = sum(1 for r in rows[:100]
                                   for cell in r.get("Cell", [])
                                   if isinstance(cell, str) and "Active" in cell)
                result["active_assays"] = active_count
        except Exception:
            result["bioactivity_count"] = 0

    except Exception as e:
        logger.error(f"fetch_compound({name}) failed: {e}")

    return result


# ============================================================================
# TOOL 5: detect_conflicts
# ============================================================================

async def detect_conflicts(entity_a: str, entity_b: str, run_id: str, db_client=None) -> list[dict]:
    """
    Detect conflicting relationships between two entities.
    If the same entity pair has multiple different relations, that's a conflict.
    """
    if not db_client:
        return []

    try:
        # Query both directions
        result1 = db_client.table("relationships") \
            .select("*") \
            .eq("run_id", run_id) \
            .ilike("entity_a", f"%{entity_a}%") \
            .ilike("entity_b", f"%{entity_b}%") \
            .execute()

        result2 = db_client.table("relationships") \
            .select("*") \
            .eq("run_id", run_id) \
            .ilike("entity_a", f"%{entity_b}%") \
            .ilike("entity_b", f"%{entity_a}%") \
            .execute()

        all_rels = (result1.data or []) + (result2.data or [])

        # Group by relation type
        by_relation: dict[str, list[dict]] = {}
        for rel in all_rels:
            r = rel.get("relation", "unknown")
            by_relation.setdefault(r, []).append(rel)

        # If more than one distinct relation → conflict
        if len(by_relation) <= 1:
            return []

        conflicts: list[dict] = []
        relations = list(by_relation.keys())
        for i, rel_a in enumerate(relations):
            for rel_b in relations[i + 1:]:
                conflicts.append({
                    "entity_a": entity_a,
                    "entity_b": entity_b,
                    "relation_1": rel_a,
                    "relation_1_papers": [r.get("source_paper_id") for r in by_relation[rel_a]],
                    "relation_1_confidence": sum(r.get("confidence", 0) for r in by_relation[rel_a]) / len(by_relation[rel_a]),
                    "relation_2": rel_b,
                    "relation_2_papers": [r.get("source_paper_id") for r in by_relation[rel_b]],
                    "relation_2_confidence": sum(r.get("confidence", 0) for r in by_relation[rel_b]) / len(by_relation[rel_b]),
                })
        return conflicts
    except Exception as e:
        logger.error(f"detect_conflicts failed: {e}")
        return []
