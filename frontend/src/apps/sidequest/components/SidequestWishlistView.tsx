import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bookmark,
  ExternalLink,
  Gamepad2,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import { SidequestGameArt } from "./SidequestGameArt";
import type { SidequestSteamSettings, SidequestWishlistItem } from "../types";

export const SidequestWishlistView: React.FC = () => {
  const [items, setItems] = useState<SidequestWishlistItem[]>([]);
  const [settings, setSettings] = useState<SidequestSteamSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [filter, setFilter] = useState<"all" | "on_sale" | "released" | "coming_soon">("all");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"discount" | "priority" | "title">("discount");

  const [addOpen, setAddOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newRelease, setNewRelease] = useState("");
  const [newComingSoon, setNewComingSoon] = useState(true);
  const [newNotes, setNewNotes] = useState("");

  const loadWishlist = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await sidequestApi.getWishlist();
      setItems(res.items);
      setSettings(res.settings);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load wishlist");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWishlist();
  }, [loadWishlist]);

  const handleSync = async () => {
    setSyncing(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await sidequestApi.syncWishlist({});
      setItems(res.items);
      setSettings(res.settings);
      setNotice(`Synced ${res.synced_count} Steam wishlist games & current prices.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Steam wishlist sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = items.filter((w) => {
      if (filter === "on_sale" && w.discount_pct <= 0) return false;
      if (filter === "coming_soon" && !w.is_coming_soon) return false;
      if (filter === "released" && w.is_coming_soon) return false;
      if (
        q &&
        !w.title.toLowerCase().includes(q) &&
        !w.genres.some((g) => g.toLowerCase().includes(q)) &&
        !w.notes.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === "discount") return b.discount_pct - a.discount_pct || b.priority - a.priority;
      if (sortBy === "priority") return b.priority - a.priority || a.title.localeCompare(b.title);
      return a.title.localeCompare(b.title);
    });
  }, [items, filter, search, sortBy]);

  const onSaleCount = items.filter((w) => w.discount_pct > 0).length;
  const comingSoonCount = items.filter((w) => w.is_coming_soon).length;

  return (
    <div className="space-y-4 text-xs">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-300 flex items-center justify-center">
            <Bookmark className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-bold text-slate-100">Wishlist &amp; Upcoming Radar</h1>
            <p className="text-[11px] text-slate-400">
              {items.length} wishlisted · {onSaleCount} on sale · {comingSoonCount} coming soon
              {settings?.last_wishlist_sync_at ? ` · Last synced ${settings.last_wishlist_sync_at.slice(0, 10)}` : ""}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleSync()}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold disabled:opacity-50"
          >
            {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            {syncing ? "Syncing..." : "Sync Steam Wishlist"}
          </button>
          <button
            type="button"
            onClick={() => setAddOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
          >
            <Plus className="w-3.5 h-3.5 text-amber-400" /> Add Watch Game
          </button>
        </div>
      </div>

      {err && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
          {err}
        </div>
      )}
      {notice && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-200">
          {notice}
        </div>
      )}

      {/* Filter Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "all", label: `All (${items.length})` },
            { id: "on_sale", label: `On Sale (${onSaleCount})` },
            { id: "coming_soon", label: `Coming Soon (${comingSoonCount})` },
            { id: "released", label: "Released" },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilter(tab.id as typeof filter)}
              className={`px-2.5 py-1 rounded-lg font-medium transition ${
                filter === tab.id
                  ? "bg-amber-500 text-slate-950 font-bold"
                  : "bg-slate-900 border border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search wishlist..."
              className="w-48 pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
          </div>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="discount">Sort: Biggest Discount</option>
            <option value="priority">Sort: Priority</option>
            <option value="title">Sort: Title A–Z</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="py-10 text-center text-slate-500">Loading wishlist...</div>
      ) : filtered.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-slate-400">
          {items.length === 0
            ? "No wishlist entries yet. Sync your Steam Wishlist (requires Steam API key + public Game details) or add upcoming games manually."
            : "No wishlist games matched this filter."}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {filtered.map((w) => (
            <div
              key={w.steam_appid}
              className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col justify-between"
            >
              <div>
                <div className="h-32 bg-slate-900 relative overflow-hidden">
                  <SidequestGameArt
                    sources={[
                      w.header_image_url,
                      w.steam_appid > 0
                        ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${w.steam_appid}/header.jpg`
                        : "",
                    ]}
                    alt={w.title}
                    className="w-full h-full"
                    iconClassName="w-7 h-7 text-slate-600"
                    fallbackLabel={w.title}
                  />
                  <div className="absolute top-2 right-2 flex items-center gap-1">
                    {w.discount_pct > 0 && (
                      <span className="px-2 py-0.5 rounded bg-emerald-500 text-slate-950 font-extrabold text-[11px]">
                        -{w.discount_pct}%
                      </span>
                    )}
                    {w.is_coming_soon && (
                      <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/45 text-amber-200 font-semibold text-[10px] backdrop-blur-sm">
                        Coming Soon
                      </span>
                    )}
                  </div>
                </div>
                <div className="p-3.5 space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-bold text-slate-100 leading-snug">{w.title}</div>
                    {w.price_formatted && (
                      <span className="text-emerald-300 font-bold shrink-0">{w.price_formatted}</span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-400 flex flex-wrap gap-2">
                    {w.release_date && <span>Release: {w.release_date}</span>}
                    {w.review_pct != null && <span>Reviews: {w.review_pct}%</span>}
                  </div>
                  {w.genres.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {w.genres.slice(0, 3).map((g) => (
                        <span
                          key={g}
                          className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300"
                        >
                          {g}
                        </span>
                      ))}
                    </div>
                  )}
                  <input
                    type="text"
                    defaultValue={w.notes}
                    placeholder="Personal note / target buy price..."
                    onBlur={async (e) => {
                      const next = e.target.value;
                      if (next !== w.notes) {
                        const updated = await sidequestApi.updateWishlistItem(w.steam_appid, {
                          notes: next,
                        });
                        setItems((prev) =>
                          prev.map((x) => (x.steam_appid === w.steam_appid ? updated : x))
                        );
                      }
                    }}
                    className="w-full px-2.5 py-1 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-600"
                  />
                </div>
              </div>
              <div className="px-3.5 pb-3 flex items-center justify-between text-[11px]">
                <div className="flex items-center gap-2">
                  {w.steam_appid > 0 && (
                    <a
                      href={`https://store.steampowered.com/app/${w.steam_appid}/`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-amber-300 hover:underline font-semibold"
                    >
                      <Tag className="w-3 h-3" /> Steam Store <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await sidequestApi.deleteWishlistItem(w.steam_appid);
                    setItems((prev) => prev.filter((x) => x.steam_appid !== w.steam_appid));
                  }}
                  title="Remove from list"
                  className="text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {addOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const created = await sidequestApi.addManualWishlistItem({
                title: newTitle,
                release_date: newRelease,
                is_coming_soon: newComingSoon,
                notes: newNotes,
              });
              setItems((prev) => [created, ...prev]);
              setNewTitle("");
              setNewRelease("");
              setNewNotes("");
              setAddOpen(false);
            }}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100">Add Upcoming / Wishlist Game</div>
              <button type="button" onClick={() => setAddOpen(false)} className="text-slate-400">
                <X className="w-4 h-4" />
              </button>
            </div>
            <input
              required
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Game title"
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              value={newRelease}
              onChange={(e) => setNewRelease(e.target.value)}
              placeholder="Expected release window (e.g. Q2 2027)"
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={newComingSoon}
                onChange={(e) => setNewComingSoon(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-500"
              />
              <span>Mark as Upcoming / Coming Soon</span>
            </label>
            <input
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="Why watching / target sale price"
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAddOpen(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
              >
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
