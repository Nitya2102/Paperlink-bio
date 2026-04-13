-- =============================================================================
-- PaperLink Bio — Supabase Schema
-- Run this in your Supabase SQL Editor (supabase.com > SQL Editor)
-- =============================================================================

-- Enable UUID extension
create extension if not exists "uuid-ossp";

-- Runs table: one row per user query
create table runs (
  id uuid primary key default uuid_generate_v4(),
  topic text not null,
  status text default 'pending',        -- pending | running | complete | error
  stage text default '',
  paper_count int default 0,
  triple_count int default 0,
  insight_count int default 0,
  active_domains text[] default '{}',
  created_at timestamptz default now()
);

-- Papers retrieved for each run
create table papers (
  id uuid primary key default uuid_generate_v4(),
  run_id uuid references runs(id) on delete cascade,
  doi text,
  title text,
  abstract text,
  authors text[],
  journal text,
  year int,
  citation_count int default 0,
  source text,                          -- 'semantic_scholar' | 'europe_pmc' | 'pubmed' | 'crossref'
  url text,
  evidence_score float default 0,
  created_at timestamptz default now()
);

-- Extracted entities from papers
create table entities (
  id uuid primary key default uuid_generate_v4(),
  run_id uuid references runs(id) on delete cascade,
  name text not null,
  entity_type text,                     -- 'drug' | 'protein' | 'disease' | 'gene' | 'compound' | 'pathway'
  domain text,
  created_at timestamptz default now()
);

-- Relationships (knowledge graph edges)
create table relationships (
  id uuid primary key default uuid_generate_v4(),
  run_id uuid references runs(id) on delete cascade,
  entity_a text not null,
  entity_a_type text,
  relation text not null,
  entity_b text not null,
  entity_b_type text,
  source_paper_id uuid references papers(id),
  confidence float default 0,
  evidence_score float default 0,
  domain text,
  created_at timestamptz default now()
);

-- Agent-generated insights and hypotheses
create table insights (
  id uuid primary key default uuid_generate_v4(),
  run_id uuid references runs(id) on delete cascade,
  type text,                            -- 'cross_domain' | 'contradiction' | 'hypothesis' | 'chain'
  title text,
  mechanism text,
  evidence_chain jsonb,                 -- array of {entity, relation, entity, domain, paper_id}
  domains text[],
  confidence float,
  experimental_validation text,
  agent_source text,
  contributing_paper_ids uuid[],
  created_at timestamptz default now()
);

-- Agent messages for debate panel
create table agent_messages (
  id uuid primary key default uuid_generate_v4(),
  run_id uuid references runs(id) on delete cascade,
  agent_name text not null,
  message_type text,                    -- 'task' | 'response' | 'broadcast' | 'query' | 'finding'
  content text not null,
  metadata jsonb,
  created_at timestamptz default now()
);

-- Enable Realtime on key tables
alter publication supabase_realtime add table runs;
alter publication supabase_realtime add table relationships;
alter publication supabase_realtime add table insights;
alter publication supabase_realtime add table agent_messages;
alter publication supabase_realtime add table papers;

-- Disable Row Level Security (RLS) for the demo so the anon key can read/write
alter table runs disable row level security;
alter table relationships disable row level security;
alter table insights disable row level security;
alter table agent_messages disable row level security;
alter table papers disable row level security;
alter table entities disable row level security;
