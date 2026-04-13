import React, { useEffect, useRef, useState } from 'react';
import { AgentMessage } from '../types';

interface Props {
  messages: AgentMessage[];
}

const AGENT_COLORS: Record<string, string> = {
  pipeline: '#64748B',
  paper_fetcher: '#38bdf8',
  entity_extractor: '#4ade80',
  evidence_scorer: '#fbbf24',
  graph_builder: '#a78bfa',
  domain_router: '#f472b6',
  bridge_agent: '#00d4aa',
  contradiction_agent: '#f87171',
  hypothesis_agent: '#c084fc',
  dispatcher: '#64748B',
  neurology_agent: '#a78bfa',
  oncology_agent: '#f87171',
  pharmacology_agent: '#fbbf24',
  genetics_agent: '#4ade80',
  immunology_agent: '#38bdf8',
  chemistry_agent: '#f472b6',
};

// Icons mapping removed to ensure no emoji usage

function timeAgo(dateStr: string): string {
  if (!dateStr) return '';
  const now = Date.now();
  const then = new Date(dateStr).getTime();
  const diff = Math.max(0, now - then);
  const seconds = Math.floor(diff / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.floor(minutes / 60)}h ago`;
}

/**
 * Remove all emoji and pictographic unicode characters from a string.
 * Catches any emoji that arrive from the DB, regardless of backend version.
 */
function stripEmojis(str: string): string {
  return str
    .replace(/[\u{1F300}-\u{1FAFF}]/gu, '')  // Misc symbols, emoticons, transport, etc.
    .replace(/[\u{2600}-\u{27BF}]/gu, '')     // Misc symbols, dingbats
    .replace(/[\u{1F000}-\u{1F02F}]/gu, '')   // Mahjong tiles
    .replace(/[\u{1F0A0}-\u{1F0FF}]/gu, '')   // Playing cards
    .replace(/\uFE0F/g, '')                   // Variation selector-16
    .replace(/\u200D/g, '')                   // Zero-width joiner
    .replace(/[\u{1F1E0}-\u{1F1FF}]/gu, '')   // Regional indicator symbols
    .replace(/  +/g, ' ')                     // Collapse double-spaces left by removal
    .trim();
}

export default function AgentDebatePanel({ messages }: Props) {
  const [isExpanded, setIsExpanded] = useState(true);
  const [expandedMsgId, setExpandedMsgId] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    if (scrollRef.current && isExpanded) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isExpanded]);

  const HIDDEN_AGENTS = ['pipeline', 'dispatcher', 'system', 'status'];

  const sorted = messages
    .filter(msg => !HIDDEN_AGENTS.includes(msg.agent_name.toLowerCase()))
    .sort((a, b) => {
      const ta = new Date(a.created_at || 0).getTime();
      const tb = new Date(b.created_at || 0).getTime();
      return ta - tb;
    });

  return (
    <div className={`debate-panel ${isExpanded ? 'expanded' : 'collapsed'}`}>
      <div className="debate-header" onClick={() => setIsExpanded(!isExpanded)}>
        <h3>
          Agent Debate Panel
          <span style={{ marginLeft: 8, color: '#00d4aa', fontWeight: 400 }}>
            ({messages.length} messages)
          </span>
        </h3>
        <span className="debate-toggle">{isExpanded ? 'Collapse' : 'Expand'}</span>
      </div>

      {isExpanded && (
        <div className="debate-messages" ref={scrollRef}>
          {sorted.length === 0 && (
            <div style={{ color: '#5a6178', fontSize: '11px', padding: '8px 0' }}>
              Agent messages will appear here as they communicate...
            </div>
          )}
          {sorted.map((msg) => {
            const color = AGENT_COLORS[msg.agent_name] || '#64748B';
            const isContentExpanded = expandedMsgId === msg.id;
            const content = msg.content || '';
            const needsTruncation = content.length > 120;

            return (
              <div key={msg.id} className="debate-message">
                <span
                  className="agent-pill"
                  style={{ background: `${color}20`, color }}
                >
                  {msg.agent_name.replace(/_/g, ' ')}
                </span>

                <span
                  className={`message-content ${isContentExpanded ? 'expanded' : 'collapsed'}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    if (needsTruncation) {
                      setExpandedMsgId(isContentExpanded ? null : msg.id);
                    }
                  }}
                  style={{ cursor: needsTruncation ? 'pointer' : 'default' }}
                >
                  {needsTruncation && !isContentExpanded
                    ? stripEmojis(content).slice(0, 120) + '…'
                    : stripEmojis(content)
                  }
                </span>
                <span className="message-time">{timeAgo(msg.created_at)}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
