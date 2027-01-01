import React, { useEffect, useMemo, useState } from "react";
import { Clock, GitBranch, Link2, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisMemory, ZettelEdge, ZettelGraphResponse, ZettelNode } from "../metis/types";

interface Props {
  refreshToken?: number;
  onStartBridgeInterview: (aId: number, bId: number, titleA: string, titleB: string) => void;
}

const CAT_COLOR: Record<string, string> = {
  investing_rule: "#d4a853",
  analysis_rule: "#34d399",
  retirement: "#fbbf24",
  project: "#38bdf8",
  gaming: "#a78bfa",
  preference: "#f472b6",
  note: "#94a3b8",
};

const EDGE_COLOR: Record<string, string> = {
  supports: "#34d399",
  tensions_with: "#fb7185",
  applies_to: "#38bdf8",
  analogy_to: "#a78bfa",
  evolved_from: "#fbbf24",
  semantic: "#475569",
};

const WIDTH = 760;
const HEIGHT = 420;

/** Deterministic radial + gentle spring relaxation layout (zero external dependencies). */
function computeLayout(nodes: ZettelNode[], edges: ZettelEdge[]) {
  const pos = new Map<number, { x: number; y: number }>();
  if (nodes.length === 0) return pos;

  // Group by category so same-domain slips start grouped smoothly
  const sorted = [...nodes].sort(
    (a, b) => a.category.localeCompare(b.category) || b.link_count - a.link_count || a.id - b.id
  );
  const cx = WIDTH / 2;
  const cy = HEIGHT / 2;
  const rx = 265;
  const ry = 152;
  sorted.forEach((n, idx) => {
    const angle = (idx / sorted.length) * Math.PI * 2 - Math.PI / 2;
    const jitter = idx % 2 === 0 ? 1 : 0.78;
    pos.set(n.id, {
      x: cx + Math.cos(angle) * rx * jitter,
      y: cy + Math.sin(angle) * ry * jitter,
    });
  });

  // 40 deterministic relaxation passes
  for (let step = 0; step < 40; step++) {
    const force = new Map<number, { fx: number; fy: number }>();
    for (const n of sorted) force.set(n.id, { fx: 0, fy: 0 });

    // Repulsion
    for (let i = 0; i < sorted.length; i++) {
      const a = sorted[i];
      const pa = pos.get(a.id)!;
      for (let j = i + 1; j < sorted.length; j++) {
        const b = sorted[j];
        const pb = pos.get(b.id)!;
        const dx = pb.x - pa.x;
        const dy = pb.y - pa.y;
        const d2 = dx * dx + dy * dy + 25;
        const d = Math.sqrt(d2);
        const rep = 2200 / d2;
        const ux = dx / d;
        const uy = dy / d;
        force.get(a.id)!.fx -= ux * rep;
        force.get(a.id)!.fy -= uy * rep;
        force.get(b.id)!.fx += ux * rep;
        force.get(b.id)!.fy += uy * rep;
      }
    }

    // Spring attraction along edges
    for (const e of edges) {
      const pa = pos.get(e.src_id);
      const pb = pos.get(e.dst_id);
      if (!pa || !pb) continue;
      const dx = pb.x - pa.x;
      const dy = pb.y - pa.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const targetLen = e.relation !== "semantic" ? 95 : 115;
      const pull = (d - targetLen) * 0.03 * Math.max(0.5, e.score);
      const ux = dx / d;
      const uy = dy / d;
      force.get(e.src_id)!.fx += ux * pull;
      force.get(e.src_id)!.fy += uy * pull;
      force.get(e.dst_id)!.fx -= ux * pull;
      force.get(e.dst_id)!.fy -= uy * pull;
    }

    // Centering + clamp
    for (const n of sorted) {
      const p = pos.get(n.id)!;
      const f = force.get(n.id)!;
      f.fx += (cx - p.x) * 0.015;
      f.fy += (cy - p.y) * 0.015;
      p.x = Math.max(48, Math.min(WIDTH - 48, p.x + Math.max(-14, Math.min(14, f.fx))));
      p.y = Math.max(36, Math.min(HEIGHT - 36, p.y + Math.max(-14, Math.min(14, f.fy))));
    }
  }
  return pos;
}

export const MetisZettelGraph: React.FC<Props> = ({ refreshToken = 0, onStartBridgeInterview }) => {
  const [graph, setGraph] = useState<ZettelGraphResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [mocFilter, setMocFilter] = useState<number>(0);
  const [history, setHistory] = useState<MetisMemory[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const loadGraph = () => {
    setLoading(true);
    void metisApi
      .getZettelGraph()
      .then((res) => {
        setGraph(res);
        if (selectedId === null && res.nodes.length > 0) {
          setSelectedId(res.nodes[0].id);
        }
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadGraph();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshToken]);

  useEffect(() => {
    if (selectedId === null) {
      setHistory([]);
      return;
    }
    let alive = true;
    setHistoryLoading(true);
    void metisApi
      .getMemoryHistory(selectedId)
      .then((r) => {
        if (alive) setHistory(r.history || []);
      })
      .catch(() => {
        if (alive) setHistory([]);
      })
      .finally(() => {
        if (alive) setHistoryLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const visibleNodes = useMemo(() => {
    if (!graph) return [];
    if (mocFilter === 0) return graph.nodes;
    const moc = graph.mocs.find((m) => m.id === mocFilter);
    if (!moc) return graph.nodes;
    const idSet = new Set(moc.node_ids);
    return graph.nodes.filter((n) => idSet.has(n.id));
  }, [graph, mocFilter]);

  const visibleEdges = useMemo(() => {
    if (!graph) return [];
    const ids = new Set(visibleNodes.map((n) => n.id));
    return graph.edges.filter((e) => ids.has(e.src_id) && ids.has(e.dst_id));
  }, [graph, visibleNodes]);

  const positions = useMemo(() => computeLayout(visibleNodes, visibleEdges), [visibleNodes, visibleEdges]);
  const nodeById = useMemo(() => new Map((graph?.nodes || []).map((n) => [n.id, n])), [graph]);
  const selectedNode = selectedId !== null ? nodeById.get(selectedId) || null : null;

  const connectedEdges = useMemo(() => {
    if (!graph || selectedId === null) return [];
    return graph.edges
      .filter((e) => e.src_id === selectedId || e.dst_id === selectedId)
      .sort((a, b) => b.score - a.score);
  }, [graph, selectedId]);

  const bridgePartner = useMemo(() => {
    if (!graph || !selectedNode) return null;
    const fromCandidates = graph.bridge_candidates.find(
      (b) => b.a_id === selectedNode.id || b.b_id === selectedNode.id
    );
    if (fromCandidates) {
      return fromCandidates.a_id === selectedNode.id
        ? { id: fromCandidates.b_id, title: fromCandidates.b_title }
        : { id: fromCandidates.a_id, title: fromCandidates.a_title };
    }
    const linkedIds = new Set(connectedEdges.map((e) => (e.src_id === selectedNode.id ? e.dst_id : e.src_id)));
    const other = graph.nodes.find(
      (n) => n.id !== selectedNode.id && n.category !== selectedNode.category && !linkedIds.has(n.id)
    );
    return other ? { id: other.id, title: other.title } : null;
  }, [connectedEdges, graph, selectedNode]);

  if (loading && !graph) {
    return (
      <div className="flex items-center justify-center py-14 text-xs text-slate-400 gap-2">
        <Loader2 className="w-4 h-4 animate-spin text-[#38bdf8]" />
        Building Zettelkasten graph...
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Legend + MOC cluster filters */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-[#09101d]/85 px-3 py-2 text-[10px]">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMocFilter(0)}
            className={`rounded-full border px-2 py-0.5 font-semibold transition ${
              mocFilter === 0
                ? "border-[#d4a853]/55 bg-[#d4a853]/20 text-[#f3dca6]"
                : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
            }`}
          >
            All ({graph?.stats.node_count ?? 0})
          </button>
          {(graph?.mocs || []).map((moc) => (
            <button
              key={moc.id}
              type="button"
              onClick={() => setMocFilter(moc.id)}
              className={`rounded-full border px-2 py-0.5 font-semibold transition ${
                mocFilter === moc.id
                  ? "border-[#38bdf8]/55 bg-[#38bdf8]/20 text-cyan-200"
                  : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
              }`}
            >
              MOC: {moc.label} ({moc.size})
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 text-slate-400">
          <span className="font-mono text-[9.5px]">
            {graph?.stats.typed_edge_count ?? 0}/{graph?.stats.edge_count ?? 0} typed
          </span>
          <button
            type="button"
            onClick={loadGraph}
            title="Refresh graph"
            className="rounded border border-slate-700 p-1 hover:border-[#38bdf8]/50 text-slate-300"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Observatory SVG Graph Canvas */}
      <div className="rounded-xl border border-slate-800/90 bg-[#060a14] overflow-hidden">
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="w-full h-[300px] md:h-[360px] block">
          {/* Edges */}
          {visibleEdges.map((e, idx) => {
            const pa = positions.get(e.src_id);
            const pb = positions.get(e.dst_id);
            if (!pa || !pb) return null;
            const isActive = selectedId !== null && (e.src_id === selectedId || e.dst_id === selectedId);
            const color = EDGE_COLOR[e.relation] || EDGE_COLOR.semantic;
            return (
              <line
                key={idx}
                x1={pa.x}
                y1={pa.y}
                x2={pb.x}
                y2={pb.y}
                stroke={color}
                strokeWidth={isActive ? 2.4 : e.relation !== "semantic" ? 1.5 : 0.9}
                strokeOpacity={selectedId === null ? (e.relation !== "semantic" ? 0.72 : 0.35) : isActive ? 0.95 : 0.14}
              />
            );
          })}

          {/* Nodes */}
          {visibleNodes.map((n) => {
            const p = positions.get(n.id);
            if (!p) return null;
            const isSel = selectedId === n.id;
            const r = Math.min(18, 9 + Math.min(6, n.link_count) * 1.3);
            const fill = CAT_COLOR[n.category] || CAT_COLOR.note;
            const label = n.title.length > 20 ? `${n.title.slice(0, 18)}…` : n.title;
            return (
              <g
                key={n.id}
                onClick={() => setSelectedId(n.id)}
                className="cursor-pointer"
              >
                {isSel && (
                  <circle cx={p.x} cy={p.y} r={r + 5} fill="none" stroke="#f3dca6" strokeWidth={1.6} strokeOpacity={0.9} />
                )}
                <circle
                  cx={p.x}
                  cy={p.y}
                  r={r}
                  fill={fill}
                  fillOpacity={isSel ? 1 : 0.82}
                  stroke="#060a14"
                  strokeWidth={1.8}
                />
                <text
                  x={p.x}
                  y={p.y + r + 11}
                  textAnchor="middle"
                  fontSize={9}
                  fill={isSel ? "#f8fafc" : "#cbd5e1"}
                  className="select-none pointer-events-none"
                >
                  #{n.id} {label}
                </text>
              </g>
            );
          })}
        </svg>

        {/* Edge Type Legend */}
        <div className="flex flex-wrap items-center gap-3 px-3 py-1.5 border-t border-slate-800/80 bg-[#09101d]/70 text-[9.5px] text-slate-400">
          {Object.entries(EDGE_COLOR).map(([rel, col]) => (
            <span key={rel} className="inline-flex items-center gap-1">
              <span className="inline-block w-2.5 h-0.5 rounded" style={{ backgroundColor: col }} />
              {rel.replace("_", " ")}
            </span>
          ))}
        </div>
      </div>

      {/* Selected Node Inspector */}
      {selectedNode && (
        <div className="rounded-xl border border-[#d4a853]/35 bg-[#09101d]/90 p-3.5 space-y-3 text-xs">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-1.5 flex-wrap">
                <span
                  className="rounded px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-[#060a14]"
                  style={{ backgroundColor: CAT_COLOR[selectedNode.category] || CAT_COLOR.note }}
                >
                  {selectedNode.category}
                </span>
                <span className="font-bold text-slate-100">
                  #{selectedNode.id} {selectedNode.title}
                </span>
              </div>
              <p className="text-[11px] text-slate-300 mt-1.5 leading-relaxed">{selectedNode.content}</p>
            </div>
            {bridgePartner && (
              <button
                type="button"
                onClick={() =>
                  onStartBridgeInterview(selectedNode.id, bridgePartner.id, selectedNode.title, bridgePartner.title)
                }
                className="shrink-0 inline-flex items-center gap-1 rounded-md border border-violet-500/45 bg-violet-500/15 hover:bg-violet-500/25 px-2.5 py-1 text-[10px] font-bold text-violet-200"
              >
                <Sparkles className="w-3 h-3" />
                Bridge w/ #{bridgePartner.id}
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80">
            <div className="space-y-1.5">
              <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                <Link2 className="w-3 h-3" /> Connected Zettels ({connectedEdges.length})
              </div>
              {connectedEdges.length === 0 ? (
                <div className="text-[11px] text-slate-500">No linked neighbors yet.</div>
              ) : (
                <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
                  {connectedEdges.map((e, i) => {
                    const oid = e.src_id === selectedNode.id ? e.dst_id : e.src_id;
                    const other = nodeById.get(oid);
                    if (!other) return null;
                    return (
                      <button
                        key={i}
                        type="button"
                        onClick={() => setSelectedId(oid)}
                        className="w-full text-left rounded-md border border-slate-800 bg-[#060a14]/80 hover:border-[#38bdf8]/50 px-2 py-1.5 transition"
                      >
                        <div className="flex items-center justify-between gap-2 text-[10.5px]">
                          <span className="font-semibold text-slate-200 truncate">
                            #{oid} {other.title}
                          </span>
                          <span
                            className="shrink-0 font-mono text-[9.5px] font-bold"
                            style={{ color: EDGE_COLOR[e.relation] || "#94a3b8" }}
                          >
                            {e.relation} · {e.score.toFixed(2)}
                          </span>
                        </div>
                        {e.rationale && <div className="text-[10px] text-slate-400 mt-0.5 truncate">{e.rationale}</div>}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-300">
                <Clock className="w-3 h-3" /> Bi-Temporal History ({history.length})
              </div>
              {historyLoading ? (
                <div className="text-[11px] text-slate-500">Loading versions...</div>
              ) : history.length <= 1 ? (
                <div className="text-[11px] text-slate-500">Original active version (no prior edits archived).</div>
              ) : (
                <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
                  {history.map((h) => (
                    <div
                      key={h.id}
                      className={`rounded-md border px-2 py-1.5 text-[10.5px] ${
                        h.status === "active"
                          ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-100"
                          : "border-slate-800 bg-[#060a14]/70 text-slate-400"
                      }`}
                    >
                      <div className="flex items-center justify-between font-mono text-[9.5px]">
                        <span className="font-bold uppercase">{h.status}</span>
                        <span>{String(h.valid_from || h.created_at).slice(0, 10)}</span>
                      </div>
                      <div className="truncate mt-0.5">{h.content}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1.5 text-[10px] text-slate-500">
            <GitBranch className="w-3 h-3" /> Click any node to re-center or launch a Bridge Interview across clusters.
          </div>
        </div>
      )}
    </div>
  );
};
