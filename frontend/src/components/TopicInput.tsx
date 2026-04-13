import React, { useState } from 'react';

interface Props {
  onSubmit: (topic: string) => void;
  isRunning: boolean;
  large?: boolean;
}

const EXAMPLES = [
  'BRAF inhibitors neurodegeneration',
  'PROTAC-mediated Degradation of Mutant Huntingtin Protein',
];

export default function TopicInput({ onSubmit, isRunning, large }: Props) {
  const [value, setValue] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (value.trim() && !isRunning) {
      onSubmit(value.trim());
    }
  };

  return (
    <div style={{ width: '100%' }}>
      <form onSubmit={handleSubmit} className={`topic-input-wrapper ${large ? 'topic-input-wrapper-large' : ''}`}>
        <input
          type="text"
          className="topic-input"
          placeholder="Enter a research topic, e.g. BRAF inhibitors and neurodegeneration"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          disabled={isRunning}
        />
        <button type="submit" className="topic-submit" disabled={isRunning || !value.trim()}>
          {isRunning ? (
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className="spinner" /> Analyzing...
            </span>
          ) : (
            'Discover'
          )}
        </button>
      </form>
      {large && (
        <div className="example-chips">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              className="example-chip"
              onClick={() => {
                setValue(ex);
                if (!isRunning) onSubmit(ex);
              }}
              disabled={isRunning}
            >
              {ex}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
