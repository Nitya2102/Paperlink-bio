# PaperLink Bio — Cross-Domain Scientific Discovery Engine

## What is PaperLink Bio

PaperLink Bio is a proof-of-concept scientific discovery engine that uses AI agents to find hidden connections across biomedical research domains. Given a research topic, it fetches papers from multiple scientific databases (Semantic Scholar, Europe PMC, PubMed, CrossRef), extracts entities and relationships using NLP, builds a real-time knowledge graph, and generates testable hypotheses by bridging findings across domains like neurology, oncology, pharmacology, genetics, immunology, and chemistry.

What makes PaperLink Bio unique is its transparent multi-agent architecture. Every step of the analysis is performed by specialized agents that communicate via the A2A (Agent-to-Agent) protocol, with every message visible in a live debate panel. The system uses MCP (Model Context Protocol) tools for all external data access, and Groq's Llama3-70B for hypothesis generation. The result is a beautiful research tool that lets you watch AI agents collaborate to discover non-obvious scientific connections.

## Architecture

```
User Input → FastAPI Backend
              ├── Paper Fetcher (A2A agent) → [Semantic Scholar, Europe PMC, PubMed, CrossRef]
              ├── Entity Extractor (A2A agent) → Regex NER + Co-occurrence Relations
              ├── Evidence Scorer (A2A agent)
              ├── Graph Builder → Supabase (realtime)
              ├── Domain Router → activates relevant agents
              ├── Domain Agents (parallel A2A) → [Neurology, Oncology, Pharmacology, Genetics, Immunology, Chemistry]
              ├── Cross-Domain Bridge (A2A)
              ├── Contradiction Agent (A2A)
              └── Hypothesis Agent → Groq Llama3-70B
React Frontend ← Supabase Realtime / Polling ← All agents write here
```

## Prerequisites

- **Python 3.11+** — [python.org](https://www.python.org/downloads/)
- **Node.js 20+** — [nodejs.org](https://nodejs.org/)
- **Free accounts** (register before setup):
  - [Groq](https://console.groq.com) — free API key for LLM (Llama3-70B)
  - [Supabase](https://supabase.com) — free project for database + realtime
  - [NCBI](https://www.ncbi.nlm.nih.gov/account/) — optional, increases PubMed rate limits

## Free API Setup

### Groq (Required for hypotheses)
1. Go to [console.groq.com](https://console.groq.com)
2. Sign up / Sign in
3. Navigate to **API Keys**
4. Create a new API key
5. Copy the key → this is your `GROQ_API_KEY`

### Supabase (Required for persistence + realtime)
1. Go to [supabase.com](https://supabase.com)
2. Create a new project (free plan)
3. Note your project URL and keys (next section)

### NCBI E-utilities (Optional)
1. Go to [ncbi.nlm.nih.gov/account](https://www.ncbi.nlm.nih.gov/account/)
2. Register for a free account
3. Go to Settings → API Key
4. Generate a key → this is your `NCBI_API_KEY`

## Supabase Setup

1. Create a free project at [supabase.com](https://supabase.com)
2. Go to **SQL Editor** in the sidebar
3. Paste the contents of `supabase/schema.sql` and click **Run**
4. Go to **Project Settings > API**:
   - Copy **Project URL** → `SUPABASE_URL`
   - Copy **anon public** key → `SUPABASE_ANON_KEY`
   - Copy **service_role** key → `SUPABASE_SERVICE_ROLE_KEY`
5. Realtime is automatically enabled by the schema SQL

## Quick Start

```bash
# 1. Clone/have the project
cd paperlink-bio

# 2. Configure environment
cp .env.example .env
# Edit .env and fill in your API keys

# 3. Install backend dependencies
cd backend
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
# source venv/bin/activate
pip install -r requirements.txt

# 4. Install frontend dependencies
cd ../frontend
npm install

# 5. Create a frontend .env for Supabase (copy your keys)
# Create frontend/.env with:
# VITE_SUPABASE_URL=your_supabase_url
# VITE_SUPABASE_ANON_KEY=your_anon_key

# 6. Start backend (in one terminal)
cd ../backend
uvicorn main:app --reload --port 8000

# 7. Start frontend (in another terminal)
cd ../frontend
npm run dev

# 8. Open http://localhost:5173 in your browser
```

## Demo Walkthrough

1. **Enter a topic**: Type "BRAF inhibitors neurodegeneration" or click the example chip
2. **Watch the Agent Debate Panel**: See agents communicating in real-time — this is the A2A protocol in action
3. **Knowledge Graph builds**: Nodes and edges appear as the Entity Extractor finds relationships
4. **Domain badges light up**: The Domain Router activates relevant domains (oncology, neurology, pharmacology)
5. **Insights appear**: Cross-domain bridges, contradictions, and hypotheses slide in from the right
6. **Click an insight**: Expand to see the evidence chain, mechanism, and validation strategy
7. **Use "Highlight in Graph"**: Press the button to highlight relevant entities in the graph
8. **Filter by domain**: Click domain buttons above the graph to focus on one domain

## A2A Protocol

The A2A (Agent-to-Agent) protocol is implemented in `backend/a2a/`:

- **`protocol.py`**: Defines `A2AMessage` (task with payload) and `A2AResponse` (result or error)
- **`dispatcher.py`**: Routes messages between agents, supports `send()` and `broadcast()`
- Every `send()` logs the message to the `agent_messages` Supabase table
- Every response is also logged
- The frontend's **Agent Debate Panel** subscribes to this table via Supabase Realtime
- This gives you a live view of agents talking, debating, and sharing findings

## MCP Tools

Five tools are exposed at `/mcp/` as HTTP endpoints:

| Tool | Endpoint | Description |
|------|----------|-------------|
| `fetch_papers` | `POST /mcp/fetch_papers` | Multi-source paper retrieval |
| `extract_entities` | `POST /mcp/extract_entities` | NER + relation extraction |
| `query_graph` | `POST /mcp/query_graph` | Query knowledge graph |
| `fetch_compound` | `POST /mcp/fetch_compound` | PubChem compound lookup |
| `detect_conflicts` | `POST /mcp/detect_conflicts` | Find contradictory relationships |

Agents call these tools via HTTP (not direct import), which you can verify in the agent messages.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| **"Connection refused" on API calls** | Make sure the backend is running on port 8000: `uvicorn main:app --reload --port 8000` |
| **Empty graph / no data** | Check `.env` has valid Supabase credentials. The app works without them using a mock DB but data won't persist. |
| **No hypotheses generated** | Check `GROQ_API_KEY` is set. Without it, the hypothesis agent returns basic fallback results. |
| **"Module not found" errors** | Make sure you activated the virtual environment: `venv\Scripts\activate` (Windows) |
| **Frontend won't start** | Run `npm install` in the `frontend/` directory first |
| **CORS errors** | The backend allows `localhost:5173` by default. Make sure both backend and frontend URLs match your `.env` |
| **Supabase realtime not working** | Make sure you ran the schema.sql which includes `alter publication supabase_realtime add table ...`. Alternatively, the app falls back to HTTP polling. |
| **Slow paper fetching** | Some APIs (especially PubMed) have rate limits. The system adds 300ms delays for PubMed. Try different topics or reduce the limit. |
