import { useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar } from "./Sidebar";
import { TopNavbar } from "./TopNavbar";

function getViewportBucket() {
  if (typeof window === "undefined") {
    return "desktop";
  }
  if (window.innerWidth >= 1280) {
    return "desktop";
  }
  if (window.innerWidth >= 768) {
    return "tablet";
  }
  return "mobile";
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => getViewportBucket() === "tablet");
  const [mobileOpen, setMobileOpen] = useState(false);
  const lastBucketRef = useRef(getViewportBucket());

  useEffect(() => {
    function handleResize() {
      const nextBucket = getViewportBucket();
      if (nextBucket !== lastBucketRef.current) {
        lastBucketRef.current = nextBucket;
        if (nextBucket === "desktop") {
          setCollapsed(false);
          setMobileOpen(false);
        } else if (nextBucket === "tablet") {
          setCollapsed(true);
          setMobileOpen(false);
        }
      }
    }
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  return (
    <div className="flex min-h-screen bg-[#F5F7FA] text-[#172033]">
      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((prev) => !prev)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopNavbar onOpenMobileMenu={() => setMobileOpen(true)} />
        <main className="mx-auto w-full min-w-0 max-w-[1440px] flex-1 p-4 md:p-5 xl:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
