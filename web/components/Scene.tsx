"use client";

import { useRef, useState } from "react";
import { Minus, Plus, RotateCcw } from "lucide-react";
import type { ResearchSource } from "@/types/research";

interface SceneProps {
  sources: ResearchSource[];
  selectedSourceId: string | null;
  onSelectSource: (source: ResearchSource) => void;
}

const initial = { yaw: 0.4, pitch: 0.15, zoom: 1 };
const goldenAngle = Math.PI * (3 - Math.sqrt(5));

export function Scene({
  sources,
  selectedSourceId,
  onSelectSource,
}: SceneProps) {
  const [view, setView] = useState(initial);
  const drag = useRef<{
    x: number;
    y: number;
    yaw: number;
    pitch: number;
  } | null>(null);
  const dots = sources
    .map((source, i) => {
      const y = 1 - (2 * (i + 0.5)) / sources.length;
      const radius = Math.sqrt(1 - y * y);
      const angle = goldenAngle * i + view.yaw;
      const x = Math.cos(angle) * radius;
      const z = Math.sin(angle) * radius;
      const rotatedY = y * Math.cos(view.pitch) - z * Math.sin(view.pitch);
      const depth = y * Math.sin(view.pitch) + z * Math.cos(view.pitch);
      const scale = 0.84 + depth * 0.18;
      return {
        source,
        depth,
        scale,
        x: 50 + x * 39 * scale * view.zoom,
        y: 50 - rotatedY * 41 * scale * view.zoom,
      };
    })
    .sort((a, b) => a.depth - b.depth);

  return (
    <div
      className="orbit-view"
      role="group"
      aria-label="Interactive research source graph"
      onPointerDown={(e) => {
        if ((e.target as Element).closest("button")) return;
        drag.current = {
          x: e.clientX,
          y: e.clientY,
          yaw: view.yaw,
          pitch: view.pitch,
        };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!drag.current) return;
        const { x, y, yaw, pitch } = drag.current;
        setView((v) => ({
          ...v,
          yaw: yaw + (e.clientX - x) * 0.009,
          pitch: pitch - (e.clientY - y) * 0.009,
        }));
      }}
      onLostPointerCapture={() => {
        drag.current = null;
      }}
    >
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {dots.map((p) => (
          <line
            key={p.source.id}
            x1="50"
            y1="50"
            x2={p.x}
            y2={p.y}
            stroke={p.source.id === selectedSourceId ? "#dcc8ff" : "#967fc0"}
            vectorEffect="non-scaling-stroke"
            opacity={
              p.source.id === selectedSourceId ? 1 : 0.22 + p.scale * 0.1
            }
          />
        ))}
      </svg>
      <span className="orbit-center" aria-hidden="true" />
      {dots.map((p) => (
        <button
          key={p.source.id}
          title={p.source.title}
          aria-label={p.source.id + " " + p.source.title}
          aria-pressed={p.source.id === selectedSourceId}
          className={"orbit-node " + p.source.tier}
          style={{
            left: p.x + "%",
            top: p.y + "%",
            transform: "translate(-50%,-50%) scale(" + p.scale + ")",
          }}
          onClick={() => onSelectSource(p.source)}
        >
          {p.source.id}
        </button>
      ))}
      <div className="orbit-toolbar">
        <span>Drag to rotate</span>
        <button
          aria-label="Zoom out"
          onClick={() =>
            setView((v) => ({ ...v, zoom: Math.max(0.6, v.zoom - 0.1) }))
          }
        >
          <Minus size={14} />
        </button>
        <button
          aria-label="Zoom in"
          onClick={() =>
            setView((v) => ({ ...v, zoom: Math.min(1.2, v.zoom + 0.1) }))
          }
        >
          <Plus size={14} />
        </button>
        <button aria-label="Reset graph view" onClick={() => setView(initial)}>
          <RotateCcw size={14} />
        </button>
      </div>
    </div>
  );
}
