import React, { useState } from 'react';
import { Insight, EvidenceStep } from '../types';

interface Props {
  insights: Insight[];
  onHighlightEntities?: (entities: string[]) => void;
}

const TYPE_ORDER: Record<string, number> = {
  hypothesis: 0,
  cross_domain: 1,
  contradiction: 2,
  chain: 3,
};

const TYPE_LABELS: Record<string, string> = {
  hypothesis: 'Hypothesis',
  cross_domain: 'Cross-Domain',
  contradiction: 'Contradiction',
  chain: 'Chain',
};

export default function InsightPanel({ insights, onHighlightEntities }: Props) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const sorted = [...insights].sort((a, b) => {
    const orderA = TYPE_ORDER[a.type] ?? 9;
    const orderB = TYPE_ORDER[b.type] ?? 9;
    if (orderA !== orderB) return orderA - orderB;
    return (b.confidence || 0) - (a.confidence || 0);
  });


  if (insights.length === 0) {
    return (
      <div className="insight-panel">
        <div className="insight-header">
          <h2>Insights</h2>
        </div>
        <div className="empty-state">
          <div className="empty-state-icon">🔬</div>
          <h3>Awaiting Analysis</h3>
          <p>Insights, hypotheses, and contradictions will appear here as agents discover them.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="insight-panel">
      <div className="insight-header">
        <h2>Insights</h2>
        <span style={{ fontSize: '11px', color: '#8b92a8' }}>{insights.length}</span>
      </div>
      <div className="insight-list">
        {sorted.map((insight) => {
          const isExpanded = expandedId === insight.id;
          return (
            <div
              key={insight.id}
              className="insight-card"
              onClick={() => setExpandedId(isExpanded ? null : insight.id)}
            >
              <div className="insight-card-header">
                <span className={`insight-type-badge ${insight.type}`}>
                  {TYPE_LABELS[insight.type] || insight.type}
                </span>
              </div>

              <div className="insight-title">
                {insight.title || 'Untitled insight'}
              </div>

              {insight.domains && insight.domains.length > 0 && (
                <div className="insight-domains">
                  {insight.domains.map((d) => (
                    <span key={d} className={`domain-pill ${d}`}>{d}</span>
                  ))}
                </div>
              )}

              <div className="confidence-bar-container">
                <div className="confidence-bar-label">
                  Confidence: {Math.round((insight.confidence || 0) * 100)}%
                </div>
                <div className="confidence-bar">
                  <div
                    className="confidence-bar-fill"
                    style={{ width: `${(insight.confidence || 0) * 100}%` }}
                  />
                </div>
              </div>

              {isExpanded && (
                <div className="insight-details">
                  {insight.mechanism && (
                    <div className="insight-mechanism">{insight.mechanism}</div>
                  )}

                  {insight.evidence_chain && insight.evidence_chain.length > 0 && (
                    <div className="insight-chain">
                      {insight.evidence_chain.map((step: EvidenceStep, i: number) => (
                        <React.Fragment key={i}>
                          <span className="chain-entity">{step.entity || '?'}</span>
                          <span className="chain-arrow">→ {step.relation || '?'} →</span>
                          {i === insight.evidence_chain.length - 1 && (
                            <span className="chain-entity">{step.target || '?'}</span>
                          )}
                        </React.Fragment>
                      ))}
                    </div>
                  )}


                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
