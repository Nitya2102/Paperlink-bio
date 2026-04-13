import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { supabase, isSupabaseConfigured } from './lib/supabase';
import { Run, Relationship, Insight, AgentMessage, GraphNode, Paper } from './types';
import TopicInput from './components/TopicInput';
import RunStatus from './components/RunStatus';
import GraphCanvas from './components/GraphCanvas';
import InsightPanel from './components/InsightPanel';
import AgentDebatePanel from './components/AgentDebatePanel';
import DomainFilter from './components/DomainFilter';
import NodeDetailPanel from './components/NodeDetailPanel';

const API_BASE = '/api';

export default function App() {
  // State
  const [run, setRun] = useState<Run | null>(null);
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<Relationship[]>([]);
  const [papers, setPapers] = useState<Paper[]>([]);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [agentMessages, setAgentMessages] = useState<AgentMessage[]>([]);
  const [domainFilter, setDomainFilter] = useState<string | null>(null);
  const [highlightEntities, setHighlightEntities] = useState<string[]>([]);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Node detail panel state
  const [selectedNode, setSelectedNode] = useState<{ entity: string; entityType: string } | null>(null);

  // Polling interval ref
  const pollingRef = React.useRef<ReturnType<typeof setInterval> | null>(null);

  // Submit a new run
  const handleSubmit = useCallback(async (topic: string) => {
    setError(null);
    setIsRunning(true);
    setNodes([]);
    setEdges([]);
    setPapers([]);
    setInsights([]);
    setAgentMessages([]);
    setDomainFilter(null);
    setHighlightEntities([]);
    setSelectedNode(null);

    try {
      const resp = await axios.post(`${API_BASE}/runs`, { topic });
      const newRun: Run = resp.data;
      setRun(newRun);
      startPolling(newRun.id);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || 'Failed to start run');
      setIsRunning(false);
    }
  }, []);

  // Polling fallback when Supabase isn't configured
  const startPolling = useCallback((runId: string) => {
    if (pollingRef.current) clearInterval(pollingRef.current);

    pollingRef.current = setInterval(async () => {
      try {
        // Fetch run status
        const runResp = await axios.get(`${API_BASE}/runs/${runId}`);
        const runData = runResp.data as Run;
        setRun(runData);

        // Fetch graph
        const graphResp = await axios.get(`${API_BASE}/runs/${runId}/graph`);
        setNodes(graphResp.data.nodes || []);
        setEdges(graphResp.data.edges || []);

        // Fetch papers
        const paperResp = await axios.get(`${API_BASE}/runs/${runId}/papers`);
        setPapers(paperResp.data.papers || []);

        // Fetch insights
        const insightResp = await axios.get(`${API_BASE}/runs/${runId}/insights`);
        setInsights(insightResp.data.insights || []);

        // Fetch agent messages
        const msgResp = await axios.get(`${API_BASE}/runs/${runId}/agent-messages`);
        setAgentMessages(msgResp.data.messages || []);

        if (runData.status === 'complete' || runData.status === 'error' || runData.status === 'cancelled') {
          setIsRunning(false);
          if (pollingRef.current) {
            clearInterval(pollingRef.current);
            pollingRef.current = null;
          }
        }
      } catch (err) {
        console.error('Polling error:', err);
      }
    }, 2000);
  }, []);

  // Supabase Realtime subscriptions
  useEffect(() => {
    if (!isSupabaseConfigured || !supabase || !run?.id) return;

    const runId = run.id;

    const runChannel = supabase
      .channel(`run-${runId}`)
      .on('postgres_changes', {
        event: 'UPDATE', schema: 'public', table: 'runs', filter: `id=eq.${runId}`,
      }, (payload: any) => {
        const updated = payload.new as Run;
        setRun(updated);
        if (updated.status === 'complete' || updated.status === 'error') setIsRunning(false);
      })
      .subscribe();

    const relChannel = supabase
      .channel(`rels-${runId}`)
      .on('postgres_changes', {
        event: 'INSERT', schema: 'public', table: 'relationships', filter: `run_id=eq.${runId}`,
      }, (payload: any) => {
        const newRel = payload.new as Relationship;
        setEdges(prev => [...prev, newRel]);
        setNodes(prev => {
          const existing = new Set(prev.map(n => n.id));
          const newNodes: GraphNode[] = [];
          if (!existing.has(newRel.entity_a))
            newNodes.push({ id: newRel.entity_a, label: newRel.entity_a, type: newRel.entity_a_type, domain: newRel.domain });
          if (!existing.has(newRel.entity_b))
            newNodes.push({ id: newRel.entity_b, label: newRel.entity_b, type: newRel.entity_b_type, domain: newRel.domain });
          return newNodes.length ? [...prev, ...newNodes] : prev;
        });
      })
      .subscribe();

    const insightChannel = supabase
      .channel(`insights-${runId}`)
      .on('postgres_changes', {
        event: 'INSERT', schema: 'public', table: 'insights', filter: `run_id=eq.${runId}`,
      }, (payload: any) => setInsights(prev => [...prev, payload.new as Insight]))
      .subscribe();

    const msgChannel = supabase
      .channel(`msgs-${runId}`)
      .on('postgres_changes', {
        event: 'INSERT', schema: 'public', table: 'agent_messages', filter: `run_id=eq.${runId}`,
      }, (payload: any) => setAgentMessages(prev => [...prev, payload.new as AgentMessage]))
      .subscribe();

    return () => {
      supabase?.removeChannel(runChannel);
      supabase?.removeChannel(relChannel);
      supabase?.removeChannel(insightChannel);
      supabase?.removeChannel(msgChannel);
    };
  }, [run?.id]);

  // Cleanup polling on unmount
  useEffect(() => {
    return () => { if (pollingRef.current) clearInterval(pollingRef.current); };
  }, []);

  // -------------------------------------------------------------------------
  // Node click — show NodeDetailPanel with all entity-specific papers.
  // Clicking the same node again closes the panel (toggle).
  // -------------------------------------------------------------------------
  const handleNodeSelected = useCallback((entity: string, entityType: string) => {
    setSelectedNode(prev =>
      prev?.entity === entity ? null : { entity, entityType }
    );
  }, []);

  const handleCloseNodePanel = useCallback(() => {
    setSelectedNode(null);
  }, []);

  return (
    <div className="app-container">
      {/* Header */}
      {run && (
        <header className="app-header">
          <div className="app-logo">
            Paper<span>Link</span> Bio
          </div>
          <div className="header-center">
            <TopicInput onSubmit={handleSubmit} isRunning={isRunning} />
          </div>
          <div className="header-right">
            <RunStatus run={run} />
          </div>
        </header>
      )}

      {/* Error banner */}
      {error && (
        <div style={{
          padding: '8px 24px',
          background: 'rgba(248, 113, 113, 0.1)',
          borderBottom: '1px solid rgba(248, 113, 113, 0.2)',
          color: '#f87171',
          fontSize: '12px',
        }}>
          Error: {error}
        </div>
      )}

      {!run ? (
        <div className="landing-page">
          <div className="landing-content">
            <div className="app-logo large-logo">
              Paper<span>Link</span> Bio
            </div>
            <h1 className="landing-tagline">Scientific Discovery Engine</h1>
            <p className="landing-description"></p>
            <TopicInput onSubmit={handleSubmit} isRunning={isRunning} large={true} />
          </div>
        </div>
      ) : (
        <>
          {/* Main Content */}
          <div className="main-content">
            {/* Graph Panel */}
            <div className="graph-panel">
              <div className="graph-header">
                <h2>Knowledge Graph</h2>
                <DomainFilter
                  activeDomains={run?.active_domains || []}
                  selectedDomain={domainFilter}
                  onSelect={setDomainFilter}
                />
              </div>

              {nodes.length > 0 ? (
                <GraphCanvas
                  nodes={nodes}
                  edges={edges}
                  domainFilter={domainFilter}
                  onNodeSelected={handleNodeSelected}
                  highlightEntities={highlightEntities}
                />
              ) : (
                <div className="empty-state">
                  <div className="empty-state-icon">
                    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="18" cy="5" r="3"></circle>
                      <circle cx="6" cy="12" r="3"></circle>
                      <circle cx="18" cy="19" r="3"></circle>
                      <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line>
                      <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line>
                    </svg>
                  </div>
                  <h3>Knowledge Graph</h3>
                  <p></p>
                </div>
              )}

              {/* Node detail panel overlays the graph */}
              {selectedNode && (
                <NodeDetailPanel
                  entity={selectedNode.entity}
                  entityType={selectedNode.entityType}
                  edges={edges}
                  papers={papers}
                  onClose={handleCloseNodePanel}
                />
              )}
            </div>

            {/* Insight Panel */}
            <InsightPanel
              insights={insights}
              onHighlightEntities={setHighlightEntities}
            />
          </div>

          {/* Agent Debate Panel */}
          <AgentDebatePanel messages={agentMessages} />
        </>
      )}
    </div>
  );
}
