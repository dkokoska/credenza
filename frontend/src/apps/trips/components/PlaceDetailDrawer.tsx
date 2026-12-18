import React, { useEffect, useState } from "react";
import {
  Bookmark,
  Clock,
  ExternalLink,
  Globe,
  Phone,
  Plus,
  Sparkles,
  Star,
  X,
} from "lucide-react";
import { getPlacePhotoUrl, tripsApi } from "../api";
import type { PlaceDetailResponse, PlaceItem, PlaceReviewVerdictResponse } from "../types";

interface Props {
  place: PlaceItem | null;
  city: string;
  stateCode: string;
  targetDay: number;
  hasActiveTrip: boolean;
  isBookmarked: boolean;
  onClose: () => void;
  onAddToTrip: (place: PlaceItem) => void;
  onToggleBookmark: (place: PlaceItem) => void;
}

const LINK_LABELS: Record<string, string> = {
  yelp: "Yelp",
  tripadvisor: "TripAdvisor",
  opentable: "OpenTable",
  resy: "Resy",
  alltrails: "AllTrails",
  google_maps: "Google Maps",
};

export const PlaceDetailDrawer: React.FC<Props> = ({
  place,
  city,
  stateCode,
  targetDay,
  hasActiveTrip,
  isBookmarked,
  onClose,
  onAddToTrip,
  onToggleBookmark,
}) => {
  const [detail, setDetail] = useState<PlaceDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailErr, setDetailErr] = useState<string | null>(null);

  const [verdict, setVerdict] = useState<PlaceReviewVerdictResponse | null>(null);
  const [loadingVerdict, setLoadingVerdict] = useState(false);
  const [verdictErr, setVerdictErr] = useState<string | null>(null);
  const [showHours, setShowHours] = useState(false);

  useEffect(() => {
    if (!place) {
      setDetail(null);
      setVerdict(null);
      setDetailErr(null);
      setVerdictErr(null);
      return;
    }
    let active = true;
    setLoadingDetail(true);
    setDetailErr(null);
    setVerdict(null);
    setVerdictErr(null);
    setShowHours(false);

    tripsApi
      .getPlaceDetail({
        place_id: place.place_id,
        name: place.name,
        city,
        state: stateCode,
        category: place.category,
      })
      .then((res) => {
        if (active) setDetail(res);
      })
      .catch((err) => {
        if (active) setDetailErr(err instanceof Error ? err.message : "Could not load place details");
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });

    return () => {
      active = false;
    };
  }, [place, city, stateCode]);

  useEffect(() => {
    if (!place) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [place, onClose]);

  if (!place) return null;

  const handleSynthesize = async () => {
    setLoadingVerdict(true);
    setVerdictErr(null);
    try {
      const res = await tripsApi.getPlaceReviewVerdict({
        place_id: place.place_id,
        name: detail?.name || place.name,
        city,
        state: stateCode,
        category: place.category,
      });
      setVerdict(res);
    } catch (err) {
      setVerdictErr(err instanceof Error ? err.message : "Cross-site synthesis failed");
    } finally {
      setLoadingVerdict(false);
    }
  };

  const photoRefs = detail?.photo_refs?.length
    ? detail.photo_refs
    : place.photo_ref
    ? [place.photo_ref]
    : [];
  const mergedLinks = {
    ...(place.review_links ?? {}),
    ...(detail?.review_links ?? {}),
  };
  const attrs = detail?.attributes?.length ? detail.attributes : place.attributes ?? [];
  const rating = detail?.rating ?? place.rating;
  const reviewCount = detail?.review_count ?? place.review_count;
  const priceTier = detail?.price_tier || place.price_tier;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex justify-end"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl bg-[#0b1120] border-l border-slate-800 h-full overflow-y-auto p-5 space-y-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-200 font-semibold">
                {place.category}
              </span>
              {priceTier && <span className="text-emerald-300 font-bold">{priceTier}</span>}
              {rating != null && (
                <span className="inline-flex items-center gap-1 text-amber-300 font-bold">
                  <Star className="w-3.5 h-3.5 fill-amber-300" />
                  {rating.toFixed(1)}
                  {reviewCount ? <span className="text-slate-400 font-normal">({reviewCount.toLocaleString()} reviews)</span> : null}
                </span>
              )}
            </div>
            <h2 className="text-base font-bold text-slate-100 mt-1">{detail?.name || place.name}</h2>
            <p className="text-xs text-slate-400 mt-0.5">{detail?.address || place.address}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-400 hover:text-slate-200"
            title="Close details"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {photoRefs.length > 0 && (
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {photoRefs.slice(0, 3).map((ref) => {
              const src = getPlacePhotoUrl(ref, 560);
              if (!src) return null;
              return (
                <img
                  key={ref}
                  src={src}
                  alt={place.name}
                  className="w-full h-28 object-cover rounded-lg border border-slate-800 bg-slate-900"
                  onError={(e) => {
                    e.currentTarget.style.display = "none";
                  }}
                />
              );
            })}
          </div>
        )}

        {(attrs.length > 0 || detail?.phone || (detail?.hours && detail.hours.length > 0) || detail?.website || place.website) && (
          <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3 space-y-2 text-xs">
            {attrs.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {attrs.map((a) => (
                  <span
                    key={a}
                    className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-200 text-[10.5px]"
                  >
                    {a}
                  </span>
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
              {detail?.phone && (
                <span className="inline-flex items-center gap-1">
                  <Phone className="w-3 h-3 text-slate-400" />
                  {detail.phone}
                </span>
              )}
              {(detail?.website || place.website) && (
                <a
                  href={detail?.website || place.website}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-sky-300 hover:underline"
                >
                  <Globe className="w-3 h-3" />
                  Official Site <ExternalLink className="w-3 h-3" />
                </a>
              )}
              {detail?.hours && detail.hours.length > 0 && (
                <button
                  type="button"
                  onClick={() => setShowHours((v) => !v)}
                  className="inline-flex items-center gap-1 text-cyan-300 hover:underline"
                >
                  <Clock className="w-3 h-3" />
                  {showHours ? "Hide Hours" : "Weekly Hours"}
                </button>
              )}
            </div>
            {showHours && detail?.hours && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 pt-1.5 border-t border-slate-800 text-[11px] text-slate-400">
                {detail.hours.map((h) => (
                  <div key={h}>{h}</div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Quick Site Links */}
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          {Object.entries(mergedLinks).map(([key, url]) => (
            <a
              key={key}
              href={url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 transition"
            >
              {LINK_LABELS[key] || key}
              <ExternalLink className="w-3 h-3 text-slate-400" />
            </a>
          ))}
        </div>

        {/* Cross-Site Verdict via Gemini Search Grounding */}
        <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3.5 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-semibold text-slate-100">Cross-Site Review Verdict</div>
              <div className="text-[11px] text-slate-400">
                Synthesizes Yelp, TripAdvisor, Eater, Michelin &amp; Reddit consensus on demand
              </div>
            </div>
            <button
              type="button"
              disabled={loadingVerdict}
              onClick={() => void handleSynthesize()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {loadingVerdict ? "Checking Web..." : verdict ? "Refresh Verdict" : "Cross-Check Yelp / TripAdvisor / Reddit"}
            </button>
          </div>

          {verdictErr && (
            <div className="p-2 rounded bg-rose-500/10 border border-rose-500/35 text-rose-300 text-[11px]">
              {verdictErr}
            </div>
          )}

          {verdict && (
            <div className="space-y-2.5 pt-2 border-t border-slate-800">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-slate-100">{verdict.verdict_headline}</span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10.5px] font-bold border ${
                    verdict.worth_it_rating === "Must-Go"
                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                      : verdict.worth_it_rating === "Tourist Trap"
                      ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                      : "bg-sky-500/15 border-sky-500/35 text-sky-200"
                  }`}
                >
                  {verdict.worth_it_rating}
                </span>
              </div>
              {verdict.consensus_summary && (
                <p className="text-slate-300 leading-relaxed">{verdict.consensus_summary}</p>
              )}
              {verdict.must_order_or_do.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold text-emerald-300 mb-1">Must-Order / Must-Do</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {verdict.must_order_or_do.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                {verdict.best_time_to_visit && (
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <span className="text-slate-400 block">Best Time</span>
                    <span className="text-slate-200">{verdict.best_time_to_visit}</span>
                  </div>
                )}
                {verdict.reservation_tip && (
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <span className="text-slate-400 block">Booking / Line Tip</span>
                    <span className="text-slate-200">{verdict.reservation_tip}</span>
                  </div>
                )}
              </div>
              {verdict.watch_outs.length > 0 && (
                <div className="text-[11px] text-amber-200">
                  <span className="font-semibold">Watch-Outs: </span>
                  {verdict.watch_outs.join(" · ")}
                </div>
              )}
              {verdict.sources_cited.length > 0 && (
                <div className="text-[10px] text-slate-500">
                  Sources synthesized: {verdict.sources_cited.join(", ")} {verdict.cached ? "· cached" : ""}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Google Places Reviews & Summary */}
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-slate-100">Google Reviews</span>
            {detail?.review_summary_uri && (
              <a
                href={detail.review_summary_uri}
                target="_blank"
                rel="noreferrer"
                className="text-[11px] text-sky-300 hover:underline inline-flex items-center gap-1"
              >
                All Google Reviews <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>

          {loadingDetail && <div className="text-slate-400 text-[11px]">Loading reviews &amp; hours...</div>}
          {detailErr && <div className="text-amber-300 text-[11px]">{detailErr}</div>}

          {detail?.review_summary_text && (
            <div className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-200 leading-relaxed">
              <div className="text-[10px] uppercase tracking-wider text-cyan-300 font-semibold mb-1">
                Google Review Summary
              </div>
              {detail.review_summary_text}
            </div>
          )}

          {detail?.reviews && detail.reviews.length > 0 ? (
            <div className="space-y-2">
              {detail.reviews.map((rv, idx) => (
                <div key={`${rv.author}-${idx}`} className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800 space-y-1">
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <span className="font-semibold text-slate-200">{rv.author}</span>
                    <div className="flex items-center gap-2 text-slate-400">
                      {rv.rating != null && (
                        <span className="text-amber-300 font-bold inline-flex items-center gap-0.5">
                          <Star className="w-3 h-3 fill-amber-300" />
                          {rv.rating.toFixed(1)}
                        </span>
                      )}
                      {rv.relative_time && <span>{rv.relative_time}</span>}
                    </div>
                  </div>
                  <p className="text-[11.5px] text-slate-300 leading-snug">{rv.text}</p>
                </div>
              ))}
            </div>
          ) : !loadingDetail ? (
            <p className="text-[11px] text-slate-400">
              No inline review excerpts returned for this listing — use the Yelp, TripAdvisor, or Google Maps buttons above.
            </p>
          ) : null}
        </div>

        {/* Sticky Footer Actions */}
        <div className="pt-2 border-t border-slate-800 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onToggleBookmark(place)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-semibold transition ${
              isBookmarked
                ? "bg-amber-500/20 border-amber-400 text-amber-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
            }`}
          >
            <Bookmark className="w-3.5 h-3.5" />
            {isBookmarked ? "Saved in Bucket List" : "Save to Bucket List"}
          </button>

          {hasActiveTrip && (
            <button
              type="button"
              onClick={() => onAddToTrip(place)}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs"
            >
              <Plus className="w-3.5 h-3.5" />
              Add to Day {targetDay}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
