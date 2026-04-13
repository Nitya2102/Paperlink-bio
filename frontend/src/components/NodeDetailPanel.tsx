import React from 'react';
import { Paper, Relationship, GraphNode } from '../types';
import { ExternalLink, X, BookOpen, BarChart2 } from 'lucide-react';

interface Props {
  entity: string;
  entityType: string;
  edges: Relationship[];
  papers: Paper[];
  onClose: () => void;
}

const ENTITY_TYPE_COLORS: Record<string, string> = {
  drug:     '#F59E0B',
  protein:  '#6366F1',
  disease:  '#EF4444',
  gene:     '#10B981',
  compound: '#EC4899',
  pathway:  '#8B5CF6',
};

export default function NodeDetailPanel({ entity, entityType, edges, papers, onClose }: Props) {
  // All edges where this entity appears
  const connected = edges.filter(
    e => e.entity_a.toLowerCase() === entity.toLowerCase() ||
         e.entity_b.toLowerCase() === entity.toLowerCase()
  );

  // Collect unique source paper IDs from connected edges
  const paperIds = Array.from(
    new Set(connected.map(e => e.source_paper_id).filter(Boolean))
  );

  // Map to full paper objects
  const sourcePapers = paperIds
    .map(id => papers.find(p => p.id === id))
    .filter((p): p is Paper => !!p);

  // Gather related entities (co-appearing in edges)
  const relatedEntities = Array.from(
    new Set(
      connected.flatMap(e => [
        e.entity_a !== entity ? e.entity_a : null,
        e.entity_b !== entity ? e.entity_b : null,
      ]).filter((x): x is string => !!x)
    )
  ).slice(0, 8);

  const color = ENTITY_TYPE_COLORS[entityType] || '#64748B';

  return (
    <div className="node-detail-panel">
      {/* Header */}
      <div className="node-detail-header">
        <div className="node-detail-title-row">
          <span
            className="node-detail-badge"
            style={{ background: `${color}22`, color, border: `1px solid ${color}44` }}
          >
            {entityType || 'entity'}
          </span>
          <h3 className="node-detail-name">{entity}</h3>
        </div>
        <button className="node-detail-close" onClick={onClose} title="Close">
          <X size={15} />
        </button>
      </div>

      {/* Stats row */}
      <div className="node-detail-stats">
        <div className="node-stat">
          <BarChart2 size={13} />
          <span>{connected.length} connection{connected.length !== 1 ? 's' : ''}</span>
        </div>
        <div className="node-stat">
          <BookOpen size={13} />
          <span>{sourcePapers.length} source paper{sourcePapers.length !== 1 ? 's' : ''}</span>
        </div>
      </div>

      {/* Relations summary */}
      {connected.length > 0 && (
        <div className="node-detail-section">
          <div className="node-detail-section-label">Relationships</div>
          <div className="node-relations-list">
            {connected.slice(0, 6).map((e, i) => {
              const isA = e.entity_a.toLowerCase() === entity.toLowerCase();
              const other = isA ? e.entity_b : e.entity_a;
              const arrow = isA ? '→' : '←';
              return (
                <div key={i} className="node-relation-row">
                  <span className="node-relation-arrow">{arrow}</span>
                  <span
                    className="node-relation-label"
                    style={{ opacity: e.relation.startsWith('not_') ? 0.6 : 1 }}
                  >
                    {e.relation}
                  </span>
                  <span className="node-relation-other">{other}</span>
                </div>
              );
            })}
            {connected.length > 6 && (
              <div className="node-relation-more">+{connected.length - 6} more</div>
            )}
          </div>
        </div>
      )}

      {/* Source papers */}
      <div className="node-detail-section">
        <div className="node-detail-section-label">Source Papers</div>
        {sourcePapers.length === 0 ? (
          <div className="node-detail-empty">No linked papers found</div>
        ) : (
          <div className="node-papers-list">
            {sourcePapers.map((paper) => (
              <div key={paper.id} className="node-paper-card">
                <div className="node-paper-title">{paper.title || 'Untitled'}</div>
                <div className="node-paper-meta">
                  {paper.journal && <span>{paper.journal}</span>}
                  {paper.year > 0 && <span>{paper.year}</span>}
                  {paper.citation_count > 0 && (
                    <span>{paper.citation_count.toLocaleString()} citations</span>
                  )}
                </div>
                {paper.url ? (
                  <a
                    href={paper.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="node-paper-link"
                  >
                    <ExternalLink size={11} />
                    Open paper
                  </a>
                ) : (
                  <a
                    href={`https://scholar.google.com/scholar?q=${encodeURIComponent(paper.title || entity)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="node-paper-link"
                  >
                    <ExternalLink size={11} />
                    Search on Scholar
                  </a>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
