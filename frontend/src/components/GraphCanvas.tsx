import React, { useEffect, useRef, useState, useCallback } from 'react';
import cytoscape, { Core, EventObject } from 'cytoscape';
// @ts-ignore
import fcose from 'cytoscape-fcose';
import { Relationship, GraphNode } from '../types';

// Register fcose layout
cytoscape.use(fcose);

const ENTITY_COLORS: Record<string, string> = {
  drug: '#F59E0B',
  protein: '#6366F1',
  disease: '#EF4444',
  gene: '#10B981',
  compound: '#EC4899',
  pathway: '#8B5CF6',
  default: '#64748B',
};

const DOMAIN_EDGE_COLORS: Record<string, string> = {
  neurology: '#a78bfa',
  oncology: '#f87171',
  pharmacology: '#fbbf24',
  genetics: '#4ade80',
  immunology: '#38bdf8',
  chemistry: '#f472b6',
  '': '#00d4aa',
};

interface Props {
  nodes: GraphNode[];
  edges: Relationship[];
  domainFilter: string | null;
  onNodeSelected?: (entity: string) => void;
  highlightEntities?: string[];
}

export default function GraphCanvas({ nodes, edges, domainFilter, onNodeSelected, highlightEntities }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const [tooltip, setTooltip] = useState<{ x: number; y: number; name: string; type: string; connections: number } | null>(null);

  // Initialize Cytoscape
  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      style: [
        {
          selector: 'node',
          style: {
            'label': 'data(label)',
            'background-color': 'data(color)',
            'color': '#ffffff',
            'font-size': '16px',
            'font-weight': 'bold',
            'font-family': "'Inter', sans-serif",
            'text-valign': 'bottom',
            'text-margin-y': 10,
            'text-background-color': 'var(--bg-primary, #0a0e1a)',
            'text-background-opacity': 0.85,
            'text-background-padding': '4px',
            'text-background-shape': 'roundrectangle',
            'width': 48,
            'height': 48,
            'border-width': 3,
            'border-color': 'data(borderColor)',
            'text-max-width': '160px',
            'text-wrap': 'ellipsis',
            'transition-property': 'opacity, background-color',
            'transition-duration': 300,
          },
        },
        {
          selector: 'edge',
          style: {
            'label': 'data(label)',
            'line-color': 'data(color)',
            'target-arrow-color': 'data(color)',
            'target-arrow-shape': 'triangle',
            'curve-style': 'unbundled-bezier',
            'control-point-distances': 40,
            'control-point-weights': 0.5,
            'width': 'data(width)',
            'font-size': '13px',
            'font-weight': 'bold',
            'font-family': "'Inter', sans-serif",
            'color': '#e8eaf0',
            'text-rotation': 'autorotate',
            'text-margin-y': -14,
            'text-background-color': 'var(--bg-primary, #0a0e1a)',
            'text-background-opacity': 0.85,
            'text-background-padding': '3px',
            'text-background-shape': 'roundrectangle',
            'opacity': 0.85,
            'transition-property': 'opacity',
            'transition-duration': 300,
          },
        },
        {
          selector: '.dimmed',
          style: {
            'opacity': 0.12,
          },
        },
        {
          selector: '.highlighted',
          style: {
            'border-width': 4,
            'border-color': '#00d4aa',
            'width': 50,
            'height': 50,
          },
        },
      ],
      layout: { name: 'preset' },
      minZoom: 0.15,
      maxZoom: 4,
      wheelSensitivity: 0.2,
    });

    cy.on('tap', 'node', (evt: EventObject) => {
      const id = evt.target.id();
      onNodeSelected?.(id);
    });

    cy.on('mouseover', 'node', (evt: EventObject) => {
      const node = evt.target;
      const pos = node.renderedPosition();
      setTooltip({
        x: pos.x + 20,
        y: pos.y - 10,
        name: node.data('label'),
        type: node.data('entityType') || 'unknown',
        connections: node.degree(false),
      });
    });

    cy.on('mouseout', 'node', () => {
      setTooltip(null);
    });

    cyRef.current = cy;

    return () => {
      cy.destroy();
    };
  }, []);

  // Update graph data
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    // To prevent a cluttered hairball, we restrict the graph to the absolute Top 15 edges.
    // Sort edges by confidence/evidence_score descending
    const sortedEdges = [...edges].sort((a, b) => (b.evidence_score || 0.4) - (a.evidence_score || 0.4));

    // Take exactly the top 15 strongest relations for extremely clean visibility
    const filteredEdges = sortedEdges.slice(0, 15);

    // Extract exactly which nodes are used in these top edges
    const topNodeIds = new Set<string>();
    for (const e of filteredEdges) {
      topNodeIds.add(e.entity_a);
      topNodeIds.add(e.entity_b);
    }

    // Filter nodes down to only those that participate in our top edges
    const filteredNodes = nodes.filter(n => topNodeIds.has(n.id));

    // Remove any straggler nodes from the canvas that didn't make the cut
    cy.nodes().forEach(node => {
      if (!topNodeIds.has(node.id())) {
        cy.remove(node); // This also removes connected edges automatically
      }
    });

    // Add new nodes
    for (const node of filteredNodes) {
      if (!cy.getElementById(node.id).length) {
        const color = ENTITY_COLORS[node.type] || ENTITY_COLORS.default;
        cy.add({
          group: 'nodes',
          data: {
            id: node.id,
            label: node.label || node.id,
            color,
            borderColor: color,
            entityType: node.type,
            domain: node.domain,
          },
        });
      }
    }

    // Add new edges
    for (const edge of filteredEdges) {
      const edgeId = `e-${edge.entity_a}-${edge.relation}-${edge.entity_b}`;
      if (!cy.getElementById(edgeId).length) {
        // Ensure both nodes exist
        if (!cy.getElementById(edge.entity_a).length) {
          const color = ENTITY_COLORS[edge.entity_a_type] || ENTITY_COLORS.default;
          cy.add({
            group: 'nodes',
            data: {
              id: edge.entity_a,
              label: edge.entity_a,
              color,
              borderColor: color,
              entityType: edge.entity_a_type,
              domain: edge.domain,
            },
          });
        }
        if (!cy.getElementById(edge.entity_b).length) {
          const color = ENTITY_COLORS[edge.entity_b_type] || ENTITY_COLORS.default;
          cy.add({
            group: 'nodes',
            data: {
              id: edge.entity_b,
              label: edge.entity_b,
              color,
              borderColor: color,
              entityType: edge.entity_b_type,
              domain: edge.domain,
            },
          });
        }

        const edgeColor = DOMAIN_EDGE_COLORS[edge.domain || ''] || DOMAIN_EDGE_COLORS[''];
        const width = Math.max(1.5, (edge.evidence_score || 0.4) * 8);

        cy.add({
          group: 'edges',
          data: {
            id: edgeId,
            source: edge.entity_a,
            target: edge.entity_b,
            label: edge.relation,
            color: edgeColor,
            width,
            domain: edge.domain,
          },
        });
      }
    }

    // Run layout if we have elements
    if (cy.elements().length > 0) {
      try {
        cy.layout({
          name: 'fcose',
          animate: true,
          animationDuration: 1000,
          randomize: true,
          fit: true,
          padding: 80,
          nodeSeparation: 250,
          idealEdgeLength: 250,
          nodeRepulsion: () => 30000,
          gravity: 0.1,
        } as any).run();
      } catch {
        // Fallback to cose layout if fcose fails
        cy.layout({
          name: 'cose',
          animate: true,
          animationDuration: 1000,
          fit: true,
          padding: 80,
          nodeRepulsion: () => 30000,
          idealEdgeLength: () => 250,
          nodeOverlap: 250,
        }).run();
      }
    }
  }, [nodes, edges]);

  // Domain filter
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.elements().forEach((el) => {
      if (!domainFilter) {
        el.removeClass('dimmed');
      } else {
        const elDomain = el.data('domain') || '';
        if (elDomain === domainFilter || !elDomain) {
          el.removeClass('dimmed');
        } else {
          el.addClass('dimmed');
        }
      }
    });
  }, [domainFilter]);

  // Highlight entities
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || !highlightEntities) return;

    cy.nodes().removeClass('highlighted');
    for (const entity of highlightEntities) {
      const node = cy.getElementById(entity);
      if (node.length) {
        node.addClass('highlighted');
      }
    }
  }, [highlightEntities]);

  // Pan Handlers
  const handlePan = (dx: number, dy: number) => {
    if (cyRef.current) {
      cyRef.current.panBy({ x: dx, y: dy });
    }
  };

  const handleZoom = (dz: number) => {
    if (cyRef.current) {
      const zoom = cyRef.current.zoom();
      cyRef.current.zoom({
        level: zoom + dz,
        renderedPosition: { x: cyRef.current.width() / 2, y: cyRef.current.height() / 2 }
      });
    }
  };

  // ... keep everything above unchanged

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      <div ref={containerRef} className="cytoscape-container" />

      {/* Interactive Controls Overlay */}
      <div className="graph-controls">
        <div className="graph-controls-group">
          <button
            onClick={() => handlePan(0, 50)}
            title="Pan Up"
            style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
          >
            ▲
          </button>

          <div className="pan-row">
            <button
              onClick={() => handlePan(50, 0)}
              title="Pan Left"
              style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
            >
              ◀
            </button>

            <button
              onClick={() => handlePan(0, -50)}
              title="Pan Down"
              style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
            >
              ▼
            </button>

            <button
              onClick={() => handlePan(-50, 0)}
              title="Pan Right"
              style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
            >
              ▶
            </button>
          </div>
        </div>

        <div className="graph-controls-group">
          <button
            onClick={() => handleZoom(0.3)}
            title="Zoom In"
            style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
          >
            ＋
          </button>

          <button
            onClick={() => handleZoom(-0.3)}
            title="Zoom Out"
            style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
          >
            －
          </button>

          <button
            onClick={() => cyRef.current?.fit()}
            title="Fit Graph"
            style={{ backgroundColor: 'white', color: '#d3d3d3', border: '1px solid #ccc', borderRadius: '4px', padding: '6px' }}
          >
            ⛶
          </button>
        </div>
      </div>

      {tooltip && (
        <div className="node-tooltip" style={{ left: tooltip.x, top: tooltip.y }}>
          <div className="tooltip-name">{tooltip.name}</div>
          <div className="tooltip-type">{tooltip.type}</div>
          <div style={{ color: '#8b92a8', fontSize: '10px', marginTop: '2px' }}>
            {tooltip.connections} connections
          </div>
        </div>
      )}
    </div>
  );
}