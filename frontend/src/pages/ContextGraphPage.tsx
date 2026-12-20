import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Background, Controls, Edge, Node, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ExternalLink, ShieldCheck } from "lucide-react";
import { apiFetch } from "../api/client";
import { PageHeader, StateBox } from "../components/ui";

interface GraphNodeData {
  id: string;
  entity_type: string;
  provider: string;
  display_name: string;
  source_url: string | null;
}

interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  relationship_type: string;
  evidence_type: string;
  evidence_ref: string;
  confidence_score: number;
}

const NODE_STYLES: Record<string, { border: string; bg: string }> = {
  PERSON: { border: "#596094", bg: "#EAECF6" },
  PR: { border: "#C26A4A", bg: "#F7E6DF" },
  ISSUE: { border: "#C98A2E", bg: "#FBF1DE" },
  PROJECT: { border: "#4D7C6B", bg: "#E4EFEA" },
  REPO: { border: "#4D7C6B", bg: "#E4EFEA" },
  DISCUSSION: { border: "#B85450", bg: "#F8E5E4" },
};

export const ContextGraphPage: React.FC = () => {
  const [selected, setSelected] = useState<GraphNodeData | null>(null);
  const { data, isLoading, error } = useQuery<{ nodes: GraphNodeData[]; edges: GraphEdgeData[] }>({
    queryKey: ["graph", "relationships"],
    queryFn: () => apiFetch("/api/graph/relationships"),
  });

  const { flowNodes, flowEdges } = useMemo(() => {
    const nodes: Node[] = (data?.nodes ?? []).map((n, idx) => {
      const style = NODE_STYLES[n.entity_type] ?? { border: "#CFC3B0", bg: "#FFFCF7" };
      return {
        id: n.id,
        position: { x: (idx % 4) * 265 + 40, y: Math.floor(idx / 4) * 145 + 40 },
        data: { label: `[${n.entity_type}] ${n.display_name}` },
        style: {
          background: style.bg,
          color: "#221F1A",
          border: `1.5px solid ${style.border}`,
          borderRadius: 14,
          padding: "10px 14px",
          fontSize: 11,
          fontWeight: 500,
          width: 230,
          boxShadow: "0 8px 20px -12px rgba(34,31,26,0.18)",
        },
      };
    });
    const edges: Edge[] = (data?.edges ?? []).map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      animated: true,
      label: `${e.relationship_type} (${Math.round(e.confidence_score * 100)}%)`,
      style: { stroke: "#C26A4A", strokeWidth: 1.5, strokeOpacity: 0.75 },
      labelStyle: { fill: "#5C5449", fontSize: 10, fontWeight: 500 },
      labelBgStyle: { fill: "#FFFCF7", fillOpacity: 0.92 },
    }));
    return { flowNodes: nodes, flowEdges: edges };
  }, [data]);

  const connectedEdges = useMemo(
    () =>
      selected
        ? (data?.edges ?? []).filter((e) => e.source === selected.id || e.target === selected.id)
        : [],
    [data, selected]
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Cross-Provider Intelligence"
        title="ContextGraph Explorer"
        subtitle="Animated evidence-backed flows connecting people, pull requests, issues, and Slack discussions."
      />

      <StateBox
        loading={isLoading}
        error={error as Error | null}
        empty={(data?.nodes.length ?? 0) === 0}
        emptyMessage="No evidence-backed graph relationships yet. Connect and sync providers first."
      >
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-4 animate-fade-up">
          <div className="lg:col-span-3 h-[560px] warm-card overflow-hidden">
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              fitView
              onNodeClick={(_e, node) => {
                const match = data?.nodes.find((n) => n.id === node.id) ?? null;
                setSelected(match);
              }}
            >
              <Background color="#DDD3C2" gap={22} />
              <Controls />
            </ReactFlow>
          </div>

          <div className="warm-card p-5 text-xs space-y-4">
            <h2 className="text-sm font-semibold text-ink">Evidence Inspector</h2>
            {selected ? (
              <div className="space-y-3 animate-fade-up">
                <div className="font-semibold text-ink text-sm leading-snug">
                  {selected.display_name}
                </div>
                <div className="inline-flex rounded-full bg-surface-elevated border border-border px-2.5 py-0.5 font-mono text-[10px] text-ink-soft">
                  {selected.entity_type} · {selected.provider}
                </div>
                {selected.source_url && (
                  <a
                    href={selected.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1.5 text-terracotta-deep hover:underline font-medium"
                  >
                    Open original record
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}

                {connectedEdges.length > 0 && (
                  <div className="pt-3 border-t border-border space-y-2.5">
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-muted">
                      <ShieldCheck className="h-3.5 w-3.5 text-sage" />
                      <span>Verified Evidence ({connectedEdges.length})</span>
                    </div>
                    {connectedEdges.map((edge) => (
                      <div key={edge.id} className="rounded-xl bg-surface-elevated/70 border border-border p-2.5 space-y-1.5">
                        <div className="font-mono text-[10px] font-semibold text-ink">
                          {edge.relationship_type}
                        </div>
                        <div className="text-[11px] text-ink-soft">{edge.evidence_ref}</div>
                        <div className="h-1.5 w-full rounded-full bg-surface overflow-hidden">
                          <div
                            className="h-full rounded-full bg-sage animate-bar-grow"
                            style={{ width: `${Math.round(edge.confidence_score * 100)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <p className="text-ink-muted leading-relaxed">
                Click any node on the canvas to inspect its origin, verified evidence chain, and
                confidence score.
              </p>
            )}
          </div>
        </div>
      </StateBox>
    </div>
  );
};
