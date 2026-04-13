"""
PaperFetcherAgent — Fetches papers from 4 sources in parallel,
deduplicates by DOI + fuzzy title, writes to Supabase.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Any

from a2a.protocol import A2AMessage, A2AResponse
from agents.base_agent import BaseAgent

logger = logging.getLogger("agents.paper_fetcher")


def _title_similarity_ratio(s1: str, s2: str) -> float:
    """Word-overlap similarity ratio between two titles (0=identical, 1=completely different).
    Uses a Jaccard-like word-set comparison — fast and DOI-free deduplication.
    """
    s1, s2 = s1.lower().strip(), s2.lower().strip()
    if s1 == s2:
        return 0.0
    if not s1 or not s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if abs(len1 - len2) / max(len1, len2) > 0.5:
        return 1.0
    set1, set2 = set(s1.split()), set(s2.split())
    if not set1 or not set2:
        return 1.0
    overlap = len(set1 & set2)
    total = max(len(set1), len(set2))
    return 1.0 - (overlap / total)


class PaperFetcherAgent(BaseAgent):
    def __init__(self, dispatcher, db, mcp_base_url: str = "http://localhost:8000"):
        super().__init__("paper_fetcher", dispatcher, db, mcp_base_url)

    async def handle(self, message: A2AMessage) -> A2AResponse:
        if message.task != "fetch_papers":
            return A2AResponse(
                correlation_id=message.correlation_id,
                sender=self.name, status="error",
                error=f"Unknown task: {message.task}",
            )

        topic = message.payload.get("topic", "")
        limit = message.payload.get("limit", 10)
        run_id = message.run_id

        await self.log_message(run_id, "finding",
            f"Starting paper search across 4 sources for: '{topic}'")

        # Fetch from all 4 sources in parallel via MCP
        sources = ["semantic_scholar", "europe_pmc", "pubmed", "crossref"]
        tasks = [
            self.call_mcp("fetch_papers", topic=topic, source=src, limit=limit)
            for src in sources
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_papers: list[dict] = []
        for i, res in enumerate(results):
            if isinstance(res, Exception):
                await self.log_message(run_id, "finding",
                    f"{sources[i]} fetch failed: {res}")
                continue
            papers = res.get("result", []) if isinstance(res, dict) else []
            await self.log_message(run_id, "finding",
                f"{sources[i]}: found {len(papers)} papers")
            all_papers.extend(papers)

        # Deduplicate by DOI
        seen_dois: set[str] = set()
        unique: list[dict] = []
        no_doi: list[dict] = []

        for p in all_papers:
            doi = (p.get("doi") or "").strip().lower()
            if doi:
                if doi not in seen_dois:
                    seen_dois.add(doi)
                    unique.append(p)
            else:
                no_doi.append(p)

        # Fuzzy title dedup for papers without DOI
        for p in no_doi:
            title = p.get("title", "")
            is_dup = False
            for existing in unique:
                if _title_similarity_ratio(title, existing.get("title", "")) < 0.15:
                    is_dup = True
                    break
            if not is_dup:
                unique.append(p)

        # Filter empty abstracts
        unique = [p for p in unique if p.get("abstract") and len(p["abstract"].strip()) > 20]

        # Sort by citation count
        unique.sort(key=lambda p: p.get("citation_count", 0) or 0, reverse=True)

        # Write to Supabase
        paper_ids: list[str] = []
        for p in unique:
            try:
                record = {
                    "run_id": run_id,
                    "doi": p.get("doi", ""),
                    "title": p.get("title", ""),
                    "abstract": p.get("abstract", ""),
                    "authors": p.get("authors", []),
                    "journal": p.get("journal", ""),
                    "year": p.get("year", 0),
                    "citation_count": p.get("citation_count", 0),
                    "source": p.get("source", ""),
                    "url": p.get("url", ""),
                }
                result = self.db.table("papers").insert(record).execute()
                if result.data and len(result.data) > 0:
                    pid = result.data[0].get("id", "")
                    paper_ids.append(pid)
                    p["id"] = pid
            except Exception as e:
                logger.error(f"Failed to insert paper: {e}")

        # Update run paper count
        try:
            self.db.table("runs").update({"paper_count": len(unique)}).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update paper_count: {e}")

        await self.log_message(run_id, "finding",
            f"Paper fetch complete: {len(unique)} unique papers from {len(all_papers)} total")

        return A2AResponse(
            correlation_id=message.correlation_id,
            sender=self.name,
            status="success",
            result={"papers": unique, "count": len(unique)},
        )
