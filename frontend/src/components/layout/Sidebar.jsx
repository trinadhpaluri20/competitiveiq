import {
  Building2,
  Database,
  FileText,
  GitCompareArrows,
  History,
  LayoutDashboard,
  Lightbulb,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  Settings,
  X,
} from "lucide-react";
import { NavLink, Link } from "react-router-dom";
import { cn } from "../../utils/cn";

export const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/competitors", label: "Competitors", icon: Building2 },
  { to: "/intelligence", label: "Intelligence Feed", icon: Radar },
  { to: "/insights", label: "AI Insights", icon: Lightbulb },
  { to: "/comparison", label: "Competitor Comparison", icon: GitCompareArrows },
  { to: "/timeline", label: "Historical Timeline", icon: History },
  { to: "/chat", label: "AI Intelligence Chat", icon: MessageSquareText },
  { to: "/reports", label: "Reports", icon: FileText },
  { to: "/settings", label: "Settings", icon: Settings },
];

function BrandLogo({ compact, onNavigate }) {
  return (
    <Link
      to="/"
      onClick={onNavigate}
      aria-label="CompetitorIQ — Go to Dashboard"
      title={compact ? "CompetitorIQ — Analyze • Monitor • Grow" : "CompetitorIQ"}
      className={cn(
        "flex items-center rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4F46E5]/30",
        compact ? "h-9 w-9 shrink-0 justify-center" : "min-w-0 flex-1"
      )}
    >
      {compact ? (
        <picture className="flex h-9 w-9 items-center justify-center">
          <source srcSet="/assets/competitoriq-symbol.webp" type="image/webp" />
          <img
            src="/assets/competitoriq-symbol.png"
            alt="CompetitorIQ"
            width={512}
            height={512}
            decoding="async"
            className="h-9 w-9 object-contain"
          />
        </picture>
      ) : (
        <picture className="flex min-w-0 items-center">
          <source srcSet="/assets/competitoriq-logo-horizontal.webp" type="image/webp" />
          <img
            src="/assets/competitoriq-logo-horizontal.png"
            alt="CompetitorIQ"
            width={1024}
            height={183}
            decoding="async"
            className="block h-auto max-h-9 w-full max-w-[184px] object-contain object-left"
          />
        </picture>
      )}
    </Link>
  );
}

function SidebarNavContent({ compact, onNavigate }) {
  return (
    <nav aria-label="Primary Navigation" className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          title={compact ? label : undefined}
          className={({ isActive }) =>
            cn(
              "group relative flex items-center rounded-lg text-sm transition-colors duration-150",
              compact ? "justify-center px-2 py-2.5" : "gap-3 px-3 py-2.5",
              isActive
                ? "bg-[#4F46E5]/[0.08] font-semibold text-[#4F46E5]"
                : "font-medium text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033]"
            )
          }
        >
          {({ isActive }) => (
            <>
              {isActive ? (
                <span
                  aria-hidden="true"
                  className="absolute inset-y-1.5 left-0 w-[3px] rounded-r bg-[#4F46E5]"
                />
              ) : null}
              <Icon
                className={cn(
                  "h-[18px] w-[18px] shrink-0",
                  isActive ? "text-[#4F46E5]" : "text-[#667085] group-hover:text-[#172033]"
                )}
                strokeWidth={1.75}
              />
              {!compact ? <span className="truncate">{label}</span> : null}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

function HindsightMemoryStrip({ compact }) {
  return (
    <div className="border-t border-[#E6EAF0] p-3">
      {compact ? (
        <div
          title="Hindsight Memory: competitoriq-intel"
          className="flex h-9 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA]"
        >
          <Database className="h-4 w-4 text-[#16A37A]" strokeWidth={1.75} />
        </div>
      ) : (
        <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3 py-2.5">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#172033]">
              <Database className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
              Hindsight Memory
            </span>
            <span
              className="h-2 w-2 rounded-full bg-[#16A37A]"
              title="Persistent bank configured"
            />
          </div>
          <p className="mt-1 truncate font-mono text-[11px] text-[#667085]">
            competitoriq-intel
          </p>
        </div>
      )}
    </div>
  );
}

export function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) {
  return (
    <>
      {/* Desktop & Tablet Light Vertical Sidebar */}
      <aside
        className={cn(
          "hidden md:flex md:flex-col md:shrink-0 border-r border-[#E6EAF0] bg-[#FFFFFF] transition-[width] duration-150",
          collapsed ? "md:w-[72px]" : "md:w-64"
        )}
      >
        <div
          className={cn(
            "flex h-16 shrink-0 items-center border-b border-[#E6EAF0]",
            collapsed ? "justify-center px-3" : "justify-between gap-2 px-4"
          )}
        >
          <BrandLogo compact={collapsed} />
          {!collapsed ? (
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[#667085] transition-colors hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
            >
              <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} />
            </button>
          ) : null}
        </div>

        {collapsed ? (
          <div className="flex justify-center border-b border-[#E6EAF0] py-2">
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Expand sidebar"
              title="Expand sidebar"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[#667085] transition-colors hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
            >
              <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        ) : null}

        <SidebarNavContent compact={collapsed} />
        <HindsightMemoryStrip compact={collapsed} />
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-[#172033]/30"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-50 flex w-64 max-w-[82vw] flex-col border-r border-[#E6EAF0] bg-[#FFFFFF]">
            <div className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-[#E6EAF0] px-4">
              <BrandLogo compact={false} onNavigate={onCloseMobile} />
              <button
                type="button"
                onClick={onCloseMobile}
                aria-label="Close navigation menu"
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>
            <SidebarNavContent compact={false} onNavigate={onCloseMobile} />
            <HindsightMemoryStrip compact={false} />
          </aside>
        </div>
      ) : null}
    </>
  );
}
