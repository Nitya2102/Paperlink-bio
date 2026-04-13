import React from 'react';
import { Run } from '../types';

interface Props {
  run: Run | null;
}

const STAGES = [
  'fetch_papers',
  'extract_entities',
  'score_evidence',
  'build_graph',
  'route_domains',
  'domain_analysis',
  'cross_domain_bridge',
  'detect_contradictions',
  'generate_hypotheses',
];

const ALL_DOMAINS = ['neurology', 'oncology', 'pharmacology', 'genetics', 'immunology', 'chemistry'];

function getStageIndex(stage: string): number {
  if (stage === 'complete') return STAGES.length;
  if (stage === 'queued' || stage === 'pending' || !stage) return -1;
  return STAGES.indexOf(stage);
}

export default function RunStatus({ run }: Props) {
  if (!run) {
    return (
      <div className="run-status">
        <span style={{ color: '#5a6178', fontSize: '11px' }}>No active run</span>
      </div>
    );
  }

  const currentIdx = getStageIndex(run.stage);
  const isComplete = run.status === 'complete';
  const isError = run.status === 'error';

  return (
    <div className="run-status">
      <div className="stage-dots">
        {STAGES.map((stage, i) => {
          let cls = 'stage-dot pending';
          if (isComplete || i < currentIdx) cls = 'stage-dot complete';
          else if (i === currentIdx) cls = 'stage-dot active';
          return <div key={stage} className={cls} title={stage.replace(/_/g, ' ')} />;
        })}
      </div>

      <div className="run-counters">
        <div className="run-counter">
          <span>Papers:</span>
          <span className="count-value">{run.paper_count || 0}</span>
        </div>
        <div className="run-counter">
          <span>Triples:</span>
          <span className="count-value">{run.triple_count || 0}</span>
        </div>
        <div className="run-counter">
          <span>Insights:</span>
          <span className="count-value">{run.insight_count || 0}</span>
        </div>
      </div>

      <div className="active-domains">
        {ALL_DOMAINS.map((d) => (
          <span
            key={d}
            className={`domain-badge ${d} ${(run.active_domains || []).includes(d) ? 'active' : ''}`}
          >
            {d.slice(0, 3)}
          </span>
        ))}
      </div>

      {isError && (
        <span style={{ color: '#f87171', fontSize: '11px', fontWeight: 600 }}>ERROR</span>
      )}
      {isComplete && (
        <span style={{ color: '#00d4aa', fontSize: '11px', fontWeight: 600 }}>COMPLETE</span>
      )}
    </div>
  );
}
