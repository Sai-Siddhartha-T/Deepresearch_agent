"use client";

import {
  motion,
  useMotionTemplate,
  useMotionValue,
  useSpring,
} from "framer-motion";
import type { ObservatoryStatus } from "./motion";

function HarmonicMeter() {
  return (
    <svg
      className="blade-wave"
      viewBox="0 0 128 24"
      fill="none"
      aria-hidden="true"
    >
      <path d="M1 13h16l5-8 8 15 7-11 5 5h16l6-9 7 15 7-11 5 5h17l5-7 7 12 6-6h10" />
      <path className="blade-wave-glint" d="M1 13h16l5-8 8 15 7-11 5 5h16l6-9 7 15 7-11 5 5h17l5-7 7 12 6-6h10" />
    </svg>
  );
}

function EvidenceDiagram() {
  return (
    <svg
      className="blade-graph"
      viewBox="0 0 104 30"
      fill="none"
      aria-hidden="true"
    >
      <path d="M12 17 48 7l42 15M12 17l78 5M48 7l42 15" />
      <circle cx="12" cy="17" r="3" />
      <circle cx="48" cy="7" r="3.5" />
      <circle cx="90" cy="22" r="3" />
      <circle className="blade-graph-pulse" cx="48" cy="7" r="1.3" />
    </svg>
  );
}

const depths = [28, 12, 42];
const scales = [1.01, 0.985, 0.96];

function Blade({
  index,
  enabled,
  status,
}: {
  index: number;
  enabled: boolean;
  status: ObservatoryStatus;
}) {
  const tiltX = useMotionValue(0);
  const tiltY = useMotionValue(0);
  const lightX = useMotionValue(46);
  const lightY = useMotionValue(14);
  const rotateX = useSpring(tiltX, { stiffness: 110, damping: 22 });
  const rotateY = useSpring(tiltY, { stiffness: 110, damping: 22 });
  const sheen = useMotionTemplate`radial-gradient(ellipse at ${lightX}% ${lightY}%, rgba(226,232,240,.12), transparent 62%)`;
  const surface = useMotionTemplate`radial-gradient(ellipse at ${lightX}% ${lightY}%, rgba(226,232,240,.075), transparent 68%), linear-gradient(120deg, rgba(7,6,15,.74), rgba(7,6,15,.58))`;

  function trackPointer(event: React.PointerEvent<HTMLDivElement>) {
    if (!enabled || event.pointerType === "touch") return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - rect.left) / Math.max(1, rect.width);
    const y = (event.clientY - rect.top) / Math.max(1, rect.height);
    tiltX.set((0.5 - y) * 3.2);
    tiltY.set((x - 0.5) * 3.2);
    lightX.set(x * 100);
    lightY.set(y * 100);
  }

  function resetPointer() {
    tiltX.set(0);
    tiltY.set(0);
    lightX.set(46);
    lightY.set(14);
  }

  return (
    <motion.article
      className={`floating-widget blade-${index}`}
      style={
        {
          rotateX,
          rotateY,
          z: depths[index],
          scale: scales[index],
          background: surface,
          "--blade-sheen": sheen,
        } as import("framer-motion").MotionStyle
      }
      onPointerMove={trackPointer}
      onPointerLeave={resetPointer}
    >
      {index === 0 && (
        <>
          <div className="blade-heading">
            <span className="blade-kicker">
              <i className="blade-live-dot" />
              SYNTHESIS ENGINE
            </span>
            <span className="blade-counter">LIVE</span>
          </div>
          <div className="blade-main">
            <strong>Multi-angle synthesis</strong>
            <HarmonicMeter />
          </div>
        </>
      )}
      {index === 1 && (
        <>
          <div className="blade-heading">
            <span className="blade-kicker">EVIDENCE GRAPH</span>
            <span className="blade-counter verified">04 VERIFIED</span>
          </div>
          <div className="blade-main">
            <strong>Every claim, traceable</strong>
            <EvidenceDiagram />
          </div>
        </>
      )}
      {index === 2 && (
        <>
          <div className="blade-heading">
            <span className="blade-kicker">SOURCE LEDGER</span>
            <span className="blade-counter ledger-state">
              {status === "researching" ? "SYNCING" : "INDEXED"}
            </span>
          </div>
          <div className="blade-main">
            <strong>Sources, in context</strong>
            <div className="ledger-pills">
              <span>arXiv · 2026</span>
              <span>Primary PDF</span>
              <span>Live Web</span>
            </div>
          </div>
        </>
      )}
    </motion.article>
  );
}

export function FloatingWidgets({
  motion: enabled,
  status,
}: {
  motion: boolean;
  status: ObservatoryStatus;
}) {
  return (
    <div
      className="floating-widgets"
      data-motion={enabled}
      data-status={status}
      aria-hidden="true"
    >
      {[0, 1, 2].map((index) => (
        <Blade
          key={index}
          index={index}
          enabled={enabled}
          status={status}
        />
      ))}
    </div>
  );
}
