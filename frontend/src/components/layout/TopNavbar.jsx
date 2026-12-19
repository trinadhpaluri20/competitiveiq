import { useCallback, useEffect, useRef, useState } from "react";
import { Bell, Calendar, Check, CheckCheck, Menu, RefreshCw, Search, Settings } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { DATE_RANGE_OPTIONS, useWorkspace } from "../../context/WorkspaceContext";
import { api, getSessionAdminKey } from "../../services/api";
import { cn } from "../../utils/cn";
import { formatDateTime } from "../../utils/formatters";

export function TopNavbar({ onOpenMobileMenu }) {
  const navigate = useNavigate();
  const {
    globalSearch,
    setGlobalSearch,
    dateRange,
    setDateRange,
    refreshTick,
    isRefreshing,
    triggerRefresh,
  } = useWorkspace();

  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isLoadingNotifs, setIsLoadingNotifs] = useState(false);
  const [notifError, setNotifError] = useState("");
  const notifRef = useRef(null);

  const loadNotifications = useCallback(async () => {
    setIsLoadingNotifs(true);
    setNotifError("");
    try {
      const data = await api.listNotifications({ limit: 15 });
      setNotifications(Array.isArray(data?.items) ? data.items : []);
      setUnreadCount(Number(data?.unread_count ?? 0));
    } catch {
      setNotifError("Unable to load notifications right now.");
    } finally {
      setIsLoadingNotifs(false);
    }
  }, []);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications, refreshTick]);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setNotificationsOpen(false);
      }
    }
    if (notificationsOpen) {
      document.addEventListener("mousedown", handleOutsideClick);
    }
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [notificationsOpen]);

  function handleSearchSubmit(event) {
    event.preventDefault();
    const q = globalSearch.trim();
    navigate(q ? `/intelligence?search=${encodeURIComponent(q)}` : "/intelligence");
  }

  async function handleMarkAllRead() {
    try {
      const res = await api.markAllNotificationsRead();
      setNotifications((prev) => prev.map((item) => ({ ...item, is_read: true })));
      setUnreadCount(Number(res?.unread_count ?? 0));
    } catch (err) {
      setNotifError(err?.message || "Failed to mark notifications as read.");
    }
  }

  async function handleNotificationClick(item) {
    if (!item.is_read && getSessionAdminKey()) {
      try {
        const res = await api.markNotificationRead(item.id, { promptForKey: false });
        setNotifications((prev) =>
          prev.map((n) => (n.id === item.id ? { ...n, is_read: true } : n))
        );
        setUnreadCount(Number(res?.unread_count ?? Math.max(0, unreadCount - 1)));
      } catch {
        // Navigate safely without noisy errors if session key is stale or absent
      }
    }
    setNotificationsOpen(false);
    navigate(
      item.competitor_id
        ? `/intelligence?competitor_id=${item.competitor_id}`
        : "/intelligence"
    );
  }

  async function handleExplicitMarkNotificationRead(event, item) {
    event.stopPropagation();
    if (item.is_read) {
      return;
    }
    setNotifError("");
    try {
      const res = await api.markNotificationRead(item.id, { promptForKey: true });
      setNotifications((prev) =>
        prev.map((n) => (n.id === item.id ? { ...n, is_read: true } : n))
      );
      setUnreadCount(Number(res?.unread_count ?? Math.max(0, unreadCount - 1)));
    } catch (err) {
      setNotifError(err?.message || "Failed to mark notification as read.");
    }
  }

  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-[#E6EAF0] bg-[#FFFFFF] px-4 md:px-6">
      {/* Left: Mobile Drawer Trigger + Global Search */}
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] text-[#172033] hover:bg-[#F5F7FA] md:hidden cursor-pointer"
        >
          <Menu className="h-4 w-4" strokeWidth={1.75} />
        </button>

        <form onSubmit={handleSearchSubmit} className="relative w-full max-w-md">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#667085]"
            strokeWidth={1.75}
          />
          <input
            id="global-search"
            name="globalSearch"
            type="search"
            autoComplete="off"
            value={globalSearch}
            onChange={(e) => setGlobalSearch(e.target.value)}
            placeholder="Search intelligence events, competitors..."
            aria-label="Global search"
            className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] pr-3 pl-9 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
          />
        </form>
      </div>

      {/* Right: Date Filter, Refresh, Notifications, Settings Shortcut */}
      <div className="flex shrink-0 items-center gap-2">
        <div className="relative hidden sm:flex items-center">
          <Calendar
            className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[#667085]"
            strokeWidth={1.75}
          />
          <select
            id="date-filter"
            name="dateFilter"
            aria-label="Date filter"
            value={dateRange}
            onChange={(e) => setDateRange(e.target.value)}
            className="h-9 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] pr-7 pl-8 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15 cursor-pointer"
          >
            {DATE_RANGE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          onClick={triggerRefresh}
          aria-label="Refresh workspace"
          title="Refresh data"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] transition-colors hover:bg-[#F5F7FA] cursor-pointer"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5 text-[#667085]", isRefreshing && "animate-spin text-[#4F46E5]")}
            strokeWidth={1.75}
          />
          <span className="hidden lg:inline">Refresh</span>
        </button>

        {/* Notifications Popover */}
        <div className="relative" ref={notifRef}>
          <button
            type="button"
            onClick={() => {
              const next = !notificationsOpen;
              setNotificationsOpen(next);
              if (next) {
                loadNotifications();
              }
            }}
            aria-label="Notifications"
            aria-expanded={notificationsOpen}
            title="Notifications"
            className="relative inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] transition-colors hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
          >
            <Bell className="h-4 w-4" strokeWidth={1.75} />
            {unreadCount > 0 ? (
              <span
                aria-label={`${unreadCount} unread notifications`}
                className="absolute -top-1 -right-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#4F46E5] px-1 text-[10px] font-semibold text-white tabular-nums"
              >
                {unreadCount > 99 ? "99+" : unreadCount}
              </span>
            ) : null}
          </button>

          {notificationsOpen ? (
            <div
              role="region"
              aria-label="Notifications panel"
              className="absolute right-0 mt-2 w-80 max-w-[90vw] rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] shadow-lg"
            >
              <div className="flex items-center justify-between border-b border-[#E6EAF0] px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-[#172033]">Notifications</span>
                  <span className="rounded-md bg-[#F5F7FA] px-2 py-0.5 text-[11px] font-medium text-[#667085] tabular-nums">
                    {unreadCount} unread
                  </span>
                </div>
                {unreadCount > 0 ? (
                  <button
                    type="button"
                    onClick={handleMarkAllRead}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#4F46E5] hover:underline cursor-pointer"
                  >
                    <CheckCheck className="h-3 w-3" strokeWidth={1.75} />
                    Mark all read
                  </button>
                ) : null}
              </div>

              <div className="max-h-80 divide-y divide-[#E6EAF0] overflow-y-auto">
                {isLoadingNotifs && notifications.length === 0 ? (
                  <p className="py-6 text-center text-xs text-[#667085]">Loading alerts...</p>
                ) : notifError ? (
                  <p className="px-4 py-5 text-center text-xs text-[#B42318]">{notifError}</p>
                ) : notifications.length === 0 ? (
                  <p className="px-4 py-6 text-center text-xs leading-5 text-[#667085]">
                    No notifications recorded yet. High-importance competitor alerts appear here
                    automatically after monitoring runs.
                  </p>
                ) : (
                  notifications.map((item) => (
                    <div
                      key={item.id}
                      className={cn(
                        "px-4 py-3 transition-colors hover:bg-[#F5F7FA]",
                        !item.is_read && "bg-[#4F46E5]/[0.03]"
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => handleNotificationClick(item)}
                        className="block w-full text-left cursor-pointer"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="line-clamp-2 text-xs font-semibold text-[#172033]">
                            {item.title}
                          </span>
                          {!item.is_read ? (
                            <span
                              title="Unread"
                              className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[#4F46E5]"
                            />
                          ) : null}
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-[#667085]">
                          {item.message}
                        </p>
                      </button>
                      <div className="mt-1.5 flex items-center justify-between gap-2 text-[10px] text-[#667085] tabular-nums">
                        <span>
                          {item.competitor_name || "System Alert"} · {formatDateTime(item.created_at)}
                        </span>
                        {!item.is_read ? (
                          <button
                            type="button"
                            onClick={(e) => handleExplicitMarkNotificationRead(e, item)}
                            className="inline-flex items-center gap-1 font-medium text-[#4F46E5] hover:underline cursor-pointer"
                          >
                            <Check className="h-3 w-3" strokeWidth={2} />
                            Mark read
                          </button>
                        ) : null}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          ) : null}
        </div>

        {/* Settings Shortcut */}
        <Link
          to="/settings"
          aria-label="Settings"
          title="Settings"
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] transition-colors hover:bg-[#F5F7FA] hover:text-[#172033]"
        >
          <Settings className="h-4 w-4" strokeWidth={1.75} />
        </Link>
      </div>
    </header>
  );
}
