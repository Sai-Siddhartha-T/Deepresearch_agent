"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

export default function Sidebar({ mobileOpen, children }: {
  mobileOpen: boolean;
  children: ReactNode;
}) {
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    try {
      setCompact(localStorage.getItem("fieldnote.sidebar.compact") === "true");
    } catch { /* Storage is optional in private browsing. */ }
  }, []);

  function toggle() {
    const next = !compact;
    setCompact(next);
    try {
      localStorage.setItem("fieldnote.sidebar.compact", String(next));
    } catch { /* The current session still supports collapsing. */ }
  }

  const label = compact ? "Expand sidebar" : "Collapse sidebar";
  const Icon = compact ? PanelLeftOpen : PanelLeftClose;
  return (
    <aside className={`rail${mobileOpen ? " open" : ""}`} data-compact={compact} aria-label="Workspace sidebar">
      <button type="button" className="rail-toggle" aria-label={label} title={label}
        aria-expanded={!compact} onClick={toggle}>
        <Icon size={16} />
      </button>
      {children}
    </aside>
  );
}
