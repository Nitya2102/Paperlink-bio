import React from 'react';

interface Props {
  activeDomains: string[];
  selectedDomain: string | null;
  onSelect: (domain: string | null) => void;
}

const DOMAINS = ['neurology', 'oncology', 'pharmacology', 'genetics', 'immunology', 'chemistry'];

export default function DomainFilter({ activeDomains, selectedDomain, onSelect }: Props) {
  return (
    <div className="domain-filter">
      <button
        className={`domain-filter-btn all ${selectedDomain === null ? 'active' : ''}`}
        onClick={() => onSelect(null)}
      >
        All
      </button>
      {DOMAINS.filter((d) => activeDomains.includes(d)).map((d) => (
        <button
          key={d}
          className={`domain-filter-btn ${d} ${selectedDomain === d ? 'active' : ''}`}
          onClick={() => onSelect(selectedDomain === d ? null : d)}
        >
          {d}
        </button>
      ))}
    </div>
  );
}
