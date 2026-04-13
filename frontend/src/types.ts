/* TypeScript interfaces for all PaperLink Bio data types */

export interface Run {
  id: string;
  topic: string;
  status: 'pending' | 'running' | 'complete' | 'error' | 'cancelled';
  stage: string;
  paper_count: number;
  triple_count: number;
  insight_count: number;
  active_domains: string[];
  created_at: string;
}

export interface Paper {
  id: string;
  run_id: string;
  doi: string;
  title: string;
  abstract: string;
  authors: string[];
  journal: string;
  year: number;
  citation_count: number;
  source: string;
  url: string;
  evidence_score: number;
  created_at: string;
}

export interface Relationship {
  id: string;
  run_id: string;
  entity_a: string;
  entity_a_type: string;
  relation: string;
  entity_b: string;
  entity_b_type: string;
  source_paper_id: string;
  confidence: number;
  evidence_score: number;
  domain: string;
  created_at: string;
}

export interface Insight {
  id: string;
  run_id: string;
  type: 'cross_domain' | 'contradiction' | 'hypothesis' | 'chain';
  title: string;
  mechanism: string;
  evidence_chain: EvidenceStep[];
  domains: string[];
  confidence: number;
  experimental_validation: string;
  agent_source: string;
  contributing_paper_ids: string[];
  created_at: string;
}

export interface EvidenceStep {
  entity: string;
  relation: string;
  target: string;
  domain?: string;
  paper_id?: string;
}

export interface AgentMessage {
  id: string;
  run_id: string;
  agent_name: string;
  message_type: 'task' | 'response' | 'broadcast' | 'query' | 'finding';
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: Relationship[];
  node_count: number;
  edge_count: number;
}

export interface GraphNode {
  id: string;
  label: string;
  type: string;
  domain: string;
}
