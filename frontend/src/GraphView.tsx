import React, { useEffect, useRef } from "react";
import cytoscape from "cytoscape";

const css = (v: string) => getComputedStyle(document.documentElement).getPropertyValue(v).trim() || "#888";

export default function GraphView({ data, search, onSelect, height = 520 }: { data: any; search?: string; onSelect?: (id: string) => void; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const cy = useRef<cytoscape.Core | null>(null);
  useEffect(() => {
    if (!ref.current || !data) return;
    const violet = css("--violet"), sky = css("--sky"), ok = css("--ok"), warn = css("--warn"), bad = css("--bad"), mute = css("--mute"), ink = css("--ink"), line = css("--line"), surface2 = css("--surface2");
    const els: cytoscape.ElementDefinition[] = [
      ...data.nodes.map((n: any) => ({ data: { id: n.id, label: n.label, type: n.type, etype: n.entity_type, conflict: n.conflict ? 1 : 0, pending: n.pending ? 1 : 0, hist: n.historical ? 1 : 0 } })),
      ...data.edges.map((e: any) => ({ data: { id: e.id, source: e.source, target: e.target, label: e.label, kind: e.kind } })),
    ];
    cy.current?.destroy();
    cy.current = cytoscape({
      container: ref.current, elements: els, wheelSensitivity: 0.25,
      layout: { name: "cose", animate: false, nodeRepulsion: () => 60000, idealEdgeLength: () => 150, componentSpacing: 140, nodeOverlap: 30, gravity: 0.4, numIter: 1500, padding: 30 } as any,
      style: [
        { selector: "node", style: { label: "data(label)", color: ink, "font-size": 10, "text-valign": "bottom", "text-margin-y": 4, "text-wrap": "ellipsis", "text-max-width": "110px", "background-color": mute, width: 18, height: 18 } },
        { selector: 'node[type="entity"]', style: { "background-color": violet, width: 30, height: 30, "font-weight": 600 } },
        { selector: 'node[etype="event"]', style: { shape: "diamond" } },
        { selector: 'node[etype="project"]', style: { shape: "round-rectangle" } },
        { selector: 'node[type="memory"]', style: { "background-color": sky, shape: "ellipse" } },
        { selector: 'node[type="source"]', style: { "background-color": ok, shape: "round-tag", width: 16, height: 16 } },
        { selector: 'node[type="period"]', style: { "background-color": surface2, "border-width": 1, "border-color": line, shape: "barrel" } },
        { selector: "node[hist = 1]", style: { opacity: 0.55 } },
        { selector: "node[pending = 1]", style: { "border-width": 2, "border-style": "dashed", "border-color": warn } },
        { selector: "node[conflict = 1]", style: { "border-width": 3, "border-color": bad, "border-style": "solid" } },
        { selector: "edge", style: { width: 1.2, "line-color": line, "target-arrow-color": line, "target-arrow-shape": "triangle", "curve-style": "bezier", label: "", "font-size": 8, color: mute, "text-rotation": "autorotate" } },
        { selector: "edge[kind='WORKS_ON'],edge[kind='MANAGES'],edge[kind='USES'],edge[kind='DEPENDS_ON'],edge[kind='PART_OF'],edge[kind='CONFLICTS_WITH'],edge[kind='REPLACED_BY']", style: { label: "data(label)" } },
        { selector: 'edge[kind="CONFLICTS_WITH"]', style: { "line-color": bad, "target-arrow-color": bad, "line-style": "dashed", width: 2.2, color: bad } },
        { selector: 'edge[kind="REPLACED_BY"]', style: { "line-color": violet, "target-arrow-color": violet, width: 2 } },
        { selector: 'edge[kind="SUPPORTED_BY"]', style: { "line-color": ok, "target-arrow-color": ok, opacity: 0.6 } },
        { selector: "edge[kind='WORKS_ON'],edge[kind='MANAGES'],edge[kind='USES'],edge[kind='DEPENDS_ON'],edge[kind='PART_OF']", style: { "line-color": sky, "target-arrow-color": sky, width: 2 } },
        { selector: ".dim", style: { opacity: 0.12 } },
        { selector: ":selected", style: { "overlay-color": violet, "overlay-opacity": 0.25 } },
      ],
    });
    cy.current.on("tap", "node", (e) => onSelect?.(e.target.id()));
    return () => { cy.current?.destroy(); cy.current = null; };
  }, [data]);
  useEffect(() => {
    const c = cy.current; if (!c) return;
    c.elements().removeClass("dim");
    if (search?.trim()) {
      const q = search.toLowerCase();
      const hit = c.nodes().filter((n) => String(n.data("label")).toLowerCase().includes(q));
      c.elements().not(hit.closedNeighborhood()).addClass("dim");
      if (hit.length) c.animate({ fit: { eles: hit, padding: 80 }, duration: 250 });
    }
  }, [search, data]);
  return <div ref={ref} style={{ height }} className="w-full rounded-lg border border-line bg-bg" role="img" aria-label="Knowledge graph" />;
}

export function Legend() {
  const items: [string, string][] = [["var(--violet)", "Entity"], ["var(--sky)", "Memory / relationship"], ["var(--ok)", "Source"], ["var(--bad)", "Conflict (red border / dashed edge)"], ["var(--warn)", "Pending (dashed border)"]];
  return <div className="flex flex-wrap gap-4 text-xs text-mute">{items.map(([c, l]) => <span key={l} className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: c }} />{l}</span>)}<span>Faded = historical</span></div>;
}
