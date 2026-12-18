import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Bookmark,
  BookOpen,
  Calendar,
  Car,
  Check,
  Compass,
  ExternalLink,
  MapPin,
  Mountain,
  Plane,
  Plus,
  Search,
  Sparkles,
  Star,
  Trash2,
  Utensils,
  X,
} from "lucide-react";
import { FolderTabShell, type FolderTabItem } from "../../../core/components/FolderTabBar";
import { getPlacePhotoUrl, tripsApi } from "../api";
import { PlaceDetailDrawer } from "../components/PlaceDetailDrawer";
import type {
  BucketGeneratedIdea,
  BucketGeneratedPlace,
  BucketGenerateResponse,
  BucketPackInfo,
  ParkItem,
  ParksSearchResponse,
  PlaceItem,
  PlacesSearchResponse,
  SavedPlaceRecord,
  TripBucketResponse,
  TripDiscoverResponse,
  TripIdeaRecord,
  TripPitchItem,
  TripStatusResponse,
  TripSummaryRecord,
  UsCityItem,
  WikivoyageGuideResponse,
} from "../types";

type DiscoverSubTab = "finder" | "places" | "guides" | "bucket";

interface Props {
  activeTrip: TripSummaryRecord | null;
  status: TripStatusResponse | null;
  usCities: UsCityItem[];
  onAddedToTrip: () => void;
  onTripDrafted: (tripId: number) => void;
  onLoggedToScrapbook?: (tripId: number) => void;
}

const PLACE_CATEGORIES = [
  { id: "dining", label: "Dining & Food" },
  { id: "museum", label: "Museums & Art" },
  { id: "attraction", label: "Top Attractions" },
  { id: "nightlife", label: "Breweries & Bars" },
  { id: "park", label: "Parks & Waterfront" },
  { id: "coffee", label: "Coffee & Bakeries" },
  { id: "hotel", label: "Hotels" },
];

const VIBE_OPTIONS = [
  { id: "food", label: "Food & Dining" },
  { id: "sports", label: "Ballparks & Sports" },
  { id: "outdoors", label: "Outdoors & Hiking" },
  { id: "parks", label: "National Parks" },
  { id: "historic", label: "Walkable & Historic" },
  { id: "museums", label: "Museums & Arts" },
  { id: "coastal", label: "Coast & Lakes" },
  { id: "breweries", label: "Breweries & Wine" },
];

const MONTH_OPTIONS = [
  "", "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

function parseInitialTab(): DiscoverSubTab {
  if (typeof window === "undefined") return "finder";
  const h = window.location.hash || "";
  const qIdx = h.indexOf("?");
  if (qIdx >= 0) {
    const sp = new URLSearchParams(h.slice(qIdx + 1));
    const t = sp.get("tab");
    if (t === "finder" || t === "places" || t === "guides" || t === "bucket") return t;
  }
  return "finder";
}

function defaultDateRange(days: number): { start: string; end: string } {
  const s = new Date();
  s.setDate(s.getDate() + 14);
  const e = new Date(s.getTime() + Math.max(1, days - 1) * 86_400_000);
  return { start: s.toISOString().slice(0, 10), end: e.toISOString().slice(0, 10) };
}

export const DiscoverPage: React.FC<Props> = ({
  activeTrip,
  status,
  usCities,
  onAddedToTrip,
  onTripDrafted,
  onLoggedToScrapbook,
}) => {
  const [subTab, setSubTab] = useState<DiscoverSubTab>(parseInitialTab);

  // Sync ?tab=... hash updates (e.g. from Itinerary "Browse Attractions" CTA or Metis)
  useEffect(() => {
    const onHashChange = () => {
      const next = parseInitialTab();
      setSubTab(next);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Shared Bucket List state + Populator state
  const [bucket, setBucket] = useState<TripBucketResponse>({ ideas: [], places: [] });
  const [packs, setPacks] = useState<BucketPackInfo[]>([]);
  const [applyingPackId, setApplyingPackId] = useState<string | null>(null);
  const [bucketNotice, setBucketNotice] = useState<string | null>(null);
  const [bucketErr, setBucketErr] = useState<string | null>(null);
  const [bucketPriorityFilter, setBucketPriorityFilter] = useState<"all" | "next_up" | "someday" | "visited">("all");
  const [showAiBuilder, setShowAiBuilder] = useState(false);
  const [aiBucketPrompt, setAiBucketPrompt] = useState("");
  const [aiGenerating, setAiGenerating] = useState(false);
  const [aiBucketResult, setAiBucketResult] = useState<BucketGenerateResponse | null>(null);
  const [savedGeneratedKeys, setSavedGeneratedKeys] = useState<Record<string, boolean>>({});
  const [showManualIdea, setShowManualIdea] = useState(false);
  const [manualCity, setManualCity] = useState("");
  const [manualState, setManualState] = useState("");
  const [manualTitle, setManualTitle] = useState("");
  const [manualPriority, setManualPriority] = useState<"next_up" | "someday">("next_up");
  const [manualSeason, setManualSeason] = useState("Fall / Spring");
  const [manualDays, setManualDays] = useState(3);
  const [manualBudget, setManualBudget] = useState(1600);
  const [manualHook, setManualHook] = useState("");
  const [savingManualIdea, setSavingManualIdea] = useState(false);
  const [visitingIdeaId, setVisitingIdeaId] = useState<number | null>(null);
  const [visitMonthYear, setVisitMonthYear] = useState("2025-07");
  const [visitRating, setVisitRating] = useState<number>(5);
  const [visitMeal, setVisitMeal] = useState("");
  const [savingVisit, setSavingVisit] = useState(false);

  const loadBucket = useCallback(async () => {
    try {
      const [data, pk] = await Promise.all([
        tripsApi.getBucket(),
        tripsApi.listBucketPacks().catch(() => [] as BucketPackInfo[]),
      ]);
      setBucket(data);
      setPacks(pk);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    void loadBucket();
  }, [loadBucket]);

  // ── Sub-tab 1: Trip Finder state ──────────────────────────────────────────
  const [homeCity, setHomeCity] = useState(status?.home_city || "Fishers, IN");
  const [homeAirport, setHomeAirport] = useState(status?.home_airport || "IND");
  const [travelRadius, setTravelRadius] = useState("anywhere_na");
  const [selectedVibes, setSelectedVibes] = useState<string[]>(["food", "outdoors"]);
  const [month, setMonth] = useState("");
  const [days, setDays] = useState(3);
  const [budgetUsd, setBudgetUsd] = useState(1800);
  const [customPrompt, setCustomPrompt] = useState("");
  const [discoverRes, setDiscoverRes] = useState<TripDiscoverResponse | null>(null);
  const [discoverLoading, setDiscoverLoading] = useState(false);
  const [discoverErr, setDiscoverErr] = useState<string | null>(null);

  // Draft-from-idea state
  const [draftTarget, setDraftTarget] = useState<{
    title: string;
    destination_city: string;
    destination_state: string;
    country: string;
    lat?: number | null;
    lon?: number | null;
    airport: string;
    vibes: string[];
    highlights: string[];
    hook: string;
    est_days: number;
    est_budget_usd: number;
  } | null>(null);
  const [draftStart, setDraftStart] = useState(() => defaultDateRange(3).start);
  const [draftEnd, setDraftEnd] = useState(() => defaultDateRange(3).end);
  const [draftBudget, setDraftBudget] = useState(1600);
  const [drafting, setDrafting] = useState(false);
  const [draftErr, setDraftErr] = useState<string | null>(null);

  useEffect(() => {
    if (status?.home_city) setHomeCity(status.home_city);
    if (status?.home_airport) setHomeAirport(status.home_airport);
  }, [status?.home_city, status?.home_airport]);

  const runDiscover = useCallback(
    async (mode: "instant" | "ai", force = false) => {
      setDiscoverLoading(true);
      setDiscoverErr(null);
      try {
        const res = await tripsApi.discoverSuggest({
          home_city: homeCity.trim(),
          home_airport: homeAirport.trim().toUpperCase(),
          travel_radius: travelRadius,
          vibes: selectedVibes,
          month,
          days,
          budget_usd: budgetUsd,
          custom_prompt: customPrompt.trim(),
          mode,
          force,
        });
        setDiscoverRes(res);
      } catch (err) {
        setDiscoverErr(err instanceof Error ? err.message : "Could not find trips");
      } finally {
        setDiscoverLoading(false);
      }
    },
    [homeCity, homeAirport, travelRadius, selectedVibes, month, days, budgetUsd, customPrompt]
  );

  useEffect(() => {
    void runDiscover("instant", false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Sub-tab 2: Places & Dining Explorer state ────────────────────────────
  const [placeLocInput, setPlaceLocInput] = useState(
    activeTrip ? `${activeTrip.destination_city}, ${activeTrip.destination_state}`.replace(/, $/, "") : "Chicago, IL"
  );
  const [placeCategory, setPlaceCategory] = useState("dining");
  const [placeQuery, setPlaceQuery] = useState("");
  const [placeSort, setPlaceSort] = useState<"default" | "rating" | "reviews">("default");
  const [targetDay, setTargetDay] = useState(1);
  const [placesRes, setPlacesRes] = useState<PlacesSearchResponse | null>(null);
  const [placesLoading, setPlacesLoading] = useState(false);
  const [placesErr, setPlacesErr] = useState<string | null>(null);
  const [addedPlaceIds, setAddedPlaceIds] = useState<Record<string, boolean>>({});
  const [drawerPlace, setDrawerPlace] = useState<PlaceItem | null>(null);
  const placesReqSeq = useRef(0);

  const parseCityState = (raw: string): { city: string; state: string } => {
    const parts = raw.split(",").map((s) => s.trim()).filter(Boolean);
    if (parts.length >= 2) return { city: parts[0], state: parts[1] };
    const matched = usCities.find(
      (c) => `${c.city}, ${c.state}`.toLowerCase() === raw.trim().toLowerCase() || c.city.toLowerCase() === raw.trim().toLowerCase()
    );
    if (matched) return { city: matched.city, state: matched.state };
    return { city: raw.trim() || "Chicago", state: "" };
  };

  const runPlacesSearch = useCallback(
    async (locOverride?: string, catOverride?: string, force = false) => {
      const seq = ++placesReqSeq.current;
      const { city, state } = parseCityState(locOverride ?? placeLocInput);
      const cat = catOverride ?? placeCategory;
      const cityMeta = usCities.find(
        (c) => c.city.toLowerCase() === city.toLowerCase() && (!state || c.state.toLowerCase() === state.toLowerCase())
      );
      setPlacesLoading(true);
      setPlacesErr(null);
      try {
        const data = await tripsApi.searchPlaces({
          city,
          state,
          lat: cityMeta?.lat,
          lon: cityMeta?.lon,
          category: cat,
          query: placeQuery.trim(),
          force,
        });
        if (seq === placesReqSeq.current) {
          setPlacesRes(data);
        }
      } catch (err) {
        if (seq === placesReqSeq.current) {
          setPlacesErr(err instanceof Error ? err.message : "Could not search places");
        }
      } finally {
        if (seq === placesReqSeq.current) {
          setPlacesLoading(false);
        }
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [placeLocInput, placeCategory, placeQuery, usCities]
  );

  useEffect(() => {
    if (subTab === "places" && !placesRes && !placesLoading) {
      void runPlacesSearch(placeLocInput, placeCategory, false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab]);

  const sortedPlaces = useMemo(() => {
    const list = [...(placesRes?.places ?? [])];
    if (placeSort === "rating") {
      list.sort((a, b) => (b.rating ?? -1) - (a.rating ?? -1) || (b.review_count ?? 0) - (a.review_count ?? 0));
    } else if (placeSort === "reviews") {
      list.sort((a, b) => (b.review_count ?? -1) - (a.review_count ?? -1));
    }
    return list;
  }, [placesRes?.places, placeSort]);

  // ── Sub-tab 3: Guides & National Parks state ─────────────────────────────
  const [guideCityInput, setGuideCityInput] = useState(
    activeTrip ? `${activeTrip.destination_city}, ${activeTrip.destination_state}`.replace(/, $/, "") : "Asheville, NC"
  );
  const [guide, setGuide] = useState<WikivoyageGuideResponse | null>(null);
  const [guideLoading, setGuideLoading] = useState(false);
  const [guideErr, setGuideErr] = useState<string | null>(null);
  const [activeGuideSection, setActiveGuideSection] = useState(0);

  const [parkState, setParkState] = useState("");
  const [parkQuery, setParkQuery] = useState("");
  const [parksRes, setParksRes] = useState<ParksSearchResponse | null>(null);
  const [parksLoading, setParksLoading] = useState(false);

  const loadGuide = useCallback(async (rawLoc?: string, force = false) => {
    const { city, state } = parseCityState(rawLoc ?? guideCityInput);
    setGuideLoading(true);
    setGuideErr(null);
    setActiveGuideSection(0);
    try {
      const data = await tripsApi.getDestinationGuide(city, state, force);
      setGuide(data);
    } catch (err) {
      setGuideErr(err instanceof Error ? err.message : "Could not load Wikivoyage guide");
    } finally {
      setGuideLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [guideCityInput, usCities]);

  const loadParks = useCallback(async (force = false) => {
    setParksLoading(true);
    try {
      const res = await tripsApi.searchParks({
        state: parkState.trim().toUpperCase(),
        q: parkQuery.trim(),
        force,
      });
      setParksRes(res);
    } catch {
      // keep existing
    } finally {
      setParksLoading(false);
    }
  }, [parkState, parkQuery]);

  useEffect(() => {
    if (subTab === "guides") {
      if (!guide && !guideLoading) void loadGuide(guideCityInput, false);
      if (!parksRes && !parksLoading) void loadParks(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab]);

  // Helpers
  const bookmarkedPlaceKeys = useMemo(() => {
    const s = new Set<string>();
    for (const p of bucket.places) {
      if (p.place_id) s.add(p.place_id);
      s.add(`${p.name.toLowerCase()}|${p.destination_city.toLowerCase()}`);
    }
    return s;
  }, [bucket.places]);

  const bookmarkedIdeaKeys = useMemo(() => {
    return new Set(bucket.ideas.map((i) => `${i.destination_city.toLowerCase()}|${i.destination_state.toLowerCase()}`));
  }, [bucket.ideas]);

  const openExploreForCity = (city: string, state: string, cat = "dining") => {
    const label = [city, state].filter(Boolean).join(", ");
    setPlaceLocInput(label);
    setPlaceCategory(cat);
    setSubTab("places");
    void runPlacesSearch(label, cat, false);
  };

  const openGuideForCity = (city: string, state: string) => {
    const label = [city, state].filter(Boolean).join(", ");
    setGuideCityInput(label);
    setSubTab("guides");
    void loadGuide(label, false);
  };

  const startDraftModal = (target: NonNullable<typeof draftTarget>) => {
    const range = defaultDateRange(target.est_days || 3);
    setDraftTarget(target);
    setDraftStart(range.start);
    setDraftEnd(range.end);
    setDraftBudget(Math.round(target.est_budget_usd || 1600));
    setDraftErr(null);
  };

  const handleConfirmDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftTarget || drafting) return;
    setDrafting(true);
    setDraftErr(null);
    try {
      const created = await tripsApi.draftTripFromIdea({
        name: draftTarget.title,
        destination_city: draftTarget.destination_city,
        destination_state: draftTarget.destination_state,
        country: draftTarget.country,
        lat: draftTarget.lat,
        lon: draftTarget.lon,
        airport: draftTarget.airport,
        start_date: draftStart,
        end_date: draftEnd,
        budget_usd: draftBudget,
        vibes: draftTarget.vibes,
        highlights: draftTarget.highlights,
        hook: draftTarget.hook,
        use_ai: true,
      });
      setDraftTarget(null);
      onTripDrafted(created.trip.id);
    } catch (err) {
      setDraftErr(err instanceof Error ? err.message : "Could not draft trip");
    } finally {
      setDrafting(false);
    }
  };

  const handleAddPlaceToActiveTrip = async (p: PlaceItem | SavedPlaceRecord) => {
    if (!activeTrip) return;
    const cat = p.category.toLowerCase();
    const mappedCat = cat.includes("museum")
      ? "museum"
      : cat.includes("hotel")
      ? "hotel"
      : cat.includes("dining") || cat.includes("restaurant") || cat.includes("food") || cat.includes("coffee") || cat.includes("bar") || cat.includes("brew")
      ? "dining"
      : "attraction";
    const key = p.place_id || p.name;
    try {
      await tripsApi.addItem(activeTrip.id, {
        day_number: targetDay,
        category: mappedCat,
        title: p.name,
        venue_name: p.name,
        address: p.address,
        lat: p.lat ?? undefined,
        lon: p.lon ?? undefined,
        external_url: p.maps_url || p.website,
        notes: [p.rating ? `Rated ${p.rating}★` : "", p.price_tier || ""].filter(Boolean).join(" · "),
      });
      setAddedPlaceIds((prev) => ({ ...prev, [key]: true }));
      onAddedToTrip();
    } catch (err) {
      setPlacesErr(err instanceof Error ? err.message : "Could not add place");
    }
  };

  const handleSavePitchIdea = async (s: TripPitchItem) => {
    await tripsApi.saveIdea({
      title: s.title,
      destination_city: s.destination_city,
      destination_state: s.destination_state,
      country: s.country,
      lat: s.lat,
      lon: s.lon,
      airport: s.airport,
      target_season: s.target_season,
      vibes: s.vibes,
      est_days: s.est_days,
      est_budget_usd: s.est_budget_usd,
      drive_hours: s.drive_hours,
      flight_note: s.flight_note,
      hook: s.hook,
      highlights: s.highlights,
      source: s.source,
    });
    await loadBucket();
  };

  const handleApplyPack = async (packId: string) => {
    setApplyingPackId(packId);
    setBucketErr(null);
    setBucketNotice(null);
    try {
      const res = await tripsApi.applyBucketPack(packId);
      setBucketNotice(
        `${res.pack_name}: added ${res.ideas_added} trip idea${res.ideas_added === 1 ? "" : "s"} & ${res.places_added} spot${res.places_added === 1 ? "" : "s"}${
          res.skipped > 0 ? ` (${res.skipped} already saved)` : ""
        }.`
      );
      await loadBucket();
    } catch (e) {
      setBucketErr(e instanceof Error ? e.message : "Could not load starter pack.");
    } finally {
      setApplyingPackId(null);
    }
  };

  const handleGenerateBucketIdeas = async (promptOverride?: string) => {
    setAiGenerating(true);
    setBucketErr(null);
    setSavedGeneratedKeys({});
    try {
      const res = await tripsApi.generateBucketIdeas({
        prompt: (promptOverride ?? aiBucketPrompt).trim(),
        count: 5,
      });
      setAiBucketResult(res);
    } catch (e) {
      setBucketErr(e instanceof Error ? e.message : "Could not generate bucket ideas.");
    } finally {
      setAiGenerating(false);
    }
  };

  const handleSaveGeneratedIdea = async (g: BucketGeneratedIdea) => {
    const key = `idea:${g.destination_city}|${g.title}`;
    await tripsApi.saveIdea({
      title: g.title,
      destination_city: g.destination_city,
      destination_state: g.destination_state,
      country: g.country,
      lat: g.lat,
      lon: g.lon,
      airport: g.airport,
      target_season: g.target_season,
      vibes: g.vibes,
      est_days: g.est_days,
      est_budget_usd: g.est_budget_usd,
      drive_hours: g.drive_hours,
      flight_note: g.flight_note,
      hook: g.hook,
      highlights: g.highlights,
      source: "ai_builder",
      priority: g.priority || "someday",
    });
    setSavedGeneratedKeys((prev) => ({ ...prev, [key]: true }));
    await loadBucket();
  };

  const handleSaveGeneratedPlace = async (p: BucketGeneratedPlace) => {
    const key = `place:${p.name}|${p.destination_city}`;
    await tripsApi.savePlace({
      name: p.name,
      category: p.category,
      destination_city: p.destination_city,
      destination_state: p.destination_state,
      price_tier: p.price_tier,
      summary: p.summary,
      review_links: p.review_links ?? {},
    });
    setSavedGeneratedKeys((prev) => ({ ...prev, [key]: true }));
    await loadBucket();
  };

  const handleSaveAllGenerated = async () => {
    if (!aiBucketResult) return;
    for (const g of aiBucketResult.ideas) {
      const k = `idea:${g.destination_city}|${g.title}`;
      if (!savedGeneratedKeys[k]) await handleSaveGeneratedIdea(g);
    }
    for (const p of aiBucketResult.places) {
      const k = `place:${p.name}|${p.destination_city}`;
      if (!savedGeneratedKeys[k]) await handleSaveGeneratedPlace(p);
    }
    setBucketNotice("Saved all AI-generated trip ideas and dining picks to your Bucket List.");
  };

  const handleManualCityInput = (val: string) => {
    setManualCity(val);
    const cleaned = val.split(",")[0].trim().toLowerCase();
    const match = usCities.find(
      (c) =>
        c.city.toLowerCase() === cleaned ||
        `${c.city}, ${c.state}`.toLowerCase() === val.trim().toLowerCase()
    );
    if (match) {
      setManualCity(match.city);
      setManualState(match.state);
    }
  };

  const handleCreateManualIdea = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualCity.trim() || savingManualIdea) return;
    setSavingManualIdea(true);
    setBucketErr(null);
    try {
      await tripsApi.saveIdea({
        title: manualTitle.trim() || `${manualCity.trim()} Getaway`,
        destination_city: manualCity.trim(),
        destination_state: manualState.trim().toUpperCase(),
        target_season: manualSeason.trim(),
        est_days: manualDays,
        est_budget_usd: manualBudget,
        hook: manualHook.trim(),
        source: "manual",
        priority: manualPriority,
      });
      setManualCity("");
      setManualState("");
      setManualTitle("");
      setManualHook("");
      setShowManualIdea(false);
      await loadBucket();
    } catch (e2) {
      setBucketErr(e2 instanceof Error ? e2.message : "Could not save idea.");
    } finally {
      setSavingManualIdea(false);
    }
  };

  const handleCyclePriority = async (idea: TripIdeaRecord) => {
    const next = idea.priority === "next_up" ? "someday" : "next_up";
    await tripsApi.updateIdea(idea.id, { priority: next });
    await loadBucket();
  };

  const handleMarkIdeaVisited = async (e: React.FormEvent, idea: TripIdeaRecord) => {
    e.preventDefault();
    if (savingVisit) return;
    setSavingVisit(true);
    setBucketErr(null);
    try {
      const logged = await tripsApi.logPriorTrip({
        name: idea.title,
        destination_city: idea.destination_city,
        destination_state: idea.destination_state,
        month_year: visitMonthYear,
        trip_rating: visitRating,
        favorite_meal: visitMeal.trim(),
      });
      setVisitingIdeaId(null);
      setVisitMeal("");
      setBucketNotice(`Logged "${idea.destination_city}" into your Scrapbook.`);
      await loadBucket();
      if (onLoggedToScrapbook) onLoggedToScrapbook(logged.trip.id);
    } catch (e2) {
      setBucketErr(e2 instanceof Error ? e2.message : "Could not log trip to Scrapbook.");
    } finally {
      setSavingVisit(false);
    }
  };

  const bucketIdeaCounts = useMemo(() => {
    let nextUp = 0;
    let someday = 0;
    let visited = 0;
    for (const it of bucket.ideas) {
      if (it.priority === "next_up") nextUp++;
      else if (it.priority === "visited") visited++;
      else someday++;
    }
    return { all: bucket.ideas.length, next_up: nextUp, someday, visited };
  }, [bucket.ideas]);

  const filteredBucketIdeas = useMemo(() => {
    if (bucketPriorityFilter === "all") return bucket.ideas;
    return bucket.ideas.filter((it) => (it.priority || "someday") === bucketPriorityFilter);
  }, [bucket.ideas, bucketPriorityFilter]);

  const handleTogglePlaceBookmark = async (p: PlaceItem) => {
    const parsedLoc = parseCityState(placeLocInput);
    const existing = bucket.places.find(
      (bp) => (p.place_id && bp.place_id === p.place_id) || (bp.name.toLowerCase() === p.name.toLowerCase() && bp.destination_city.toLowerCase() === parsedLoc.city.toLowerCase())
    );
    if (existing) {
      await tripsApi.deleteSavedPlace(existing.id);
    } else {
      await tripsApi.savePlace({
        place_id: p.place_id,
        name: p.name,
        category: p.category,
        destination_city: parsedLoc.city,
        destination_state: parsedLoc.state,
        address: p.address,
        lat: p.lat,
        lon: p.lon,
        rating: p.rating,
        review_count: p.review_count,
        price_tier: p.price_tier,
        summary: p.summary,
        website: p.website,
        maps_url: p.maps_url,
        review_links: p.review_links ?? {},
      });
    }
    await loadBucket();
  };

  const bucketTotal = bucket.ideas.length + bucket.places.length;
  const folderTabs: FolderTabItem[] = [
    { id: "finder", label: "Trip Finder", icon: <Compass className="w-3.5 h-3.5" /> },
    { id: "places", label: "Places & Dining", icon: <Utensils className="w-3.5 h-3.5" /> },
    { id: "guides", label: "Guides & Parks", icon: <BookOpen className="w-3.5 h-3.5" /> },
    {
      id: "bucket",
      label: "Bucket List",
      icon: <Bookmark className="w-3.5 h-3.5" />,
      badge: bucketTotal > 0 ? (
        <span className="px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-200 text-[10px] font-bold">
          {bucketTotal}
        </span>
      ) : undefined,
    },
  ];

  const activePlaceCity = parseCityState(placeLocInput);

  return (
    <div className="space-y-4">
      <datalist id="wayfinder-na-cities">
        {usCities.map((c) => (
          <option key={`${c.city}-${c.state}`} value={`${c.city}, ${c.state}`} />
        ))}
      </datalist>

      <FolderTabShell
        tabs={folderTabs}
        activeTab={subTab}
        onTabChange={(t) => setSubTab(t as DiscoverSubTab)}
        accent="cyan"
        ariaLabel="Wayfinder Discover sections"
      />

      {/* Inline Auto-Draft Trip Confirmation Banner */}
      {draftTarget && (
        <form
          onSubmit={handleConfirmDraft}
          className="bg-slate-900/95 border border-cyan-500/50 rounded-xl p-4 space-y-3 text-xs shadow-lg"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-bold text-cyan-200">
                Auto-Draft Full Trip: {draftTarget.title}
              </div>
              <div className="text-[11px] text-slate-400">
                Creates a Day 1–N starter itinerary, budget estimates, and smart packing list for{" "}
                {draftTarget.destination_city}, {draftTarget.destination_state}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDraftTarget(null)}
              className="text-slate-400 hover:text-slate-200 text-xs underline"
            >
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">Start Date</label>
              <input
                type="date"
                value={draftStart}
                onChange={(e) => setDraftStart(e.target.value)}
                required
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">End Date</label>
              <input
                type="date"
                value={draftEnd}
                onChange={(e) => setDraftEnd(e.target.value)}
                required
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">Budget (USD)</label>
              <input
                type="number"
                min={100}
                step={50}
                value={draftBudget}
                onChange={(e) => setDraftBudget(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <div className="flex items-end">
              <button
                type="submit"
                disabled={drafting}
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {drafting ? "Drafting Itinerary..." : "Create & Open Trip"}
              </button>
            </div>
          </div>
          {draftErr && <div className="text-rose-300 text-[11px]">{draftErr}</div>}
        </form>
      )}

      {/* ── SUB-TAB 1: TRIP FINDER ───────────────────────────────────────────── */}
      {subTab === "finder" && (
        <div className="space-y-4 text-xs">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5">
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">Origin City</label>
                <input
                  type="text"
                  value={homeCity}
                  onChange={(e) => setHomeCity(e.target.value)}
                  placeholder="Fishers, IN"
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">Distance / Scope</label>
                <select
                  value={travelRadius}
                  onChange={(e) => setTravelRadius(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                >
                  <option value="drive_4h">Driveable ≤ 4h</option>
                  <option value="drive_8h">Road Trip ≤ 8h</option>
                  <option value="flight_short">Easy Flight / Road</option>
                  <option value="anywhere_na">Anywhere U.S. + Canada</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">Month</label>
                <select
                  value={month}
                  onChange={(e) => setMonth(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                >
                  <option value="">Any Month</option>
                  {MONTH_OPTIONS.filter(Boolean).map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">Length</label>
                <select
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                >
                  {[2, 3, 4, 5, 7].map((d) => (
                    <option key={d} value={d}>{d} Days</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">Budget (USD)</label>
                <input
                  type="number"
                  min={300}
                  step={100}
                  value={budgetUsd}
                  onChange={(e) => setBudgetUsd(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <div className="flex items-end gap-1.5">
                <button
                  type="button"
                  disabled={discoverLoading}
                  onClick={() => void runDiscover("instant", true)}
                  className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 font-semibold"
                >
                  Match
                </button>
                <button
                  type="button"
                  disabled={discoverLoading}
                  onClick={() => void runDiscover("ai", true)}
                  className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50"
                  title="Search U.S. & Canada for personalized trips with live grounding"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  AI Pitch
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {VIBE_OPTIONS.map((v) => {
                const active = selectedVibes.includes(v.id);
                return (
                  <button
                    key={v.id}
                    type="button"
                    onClick={() =>
                      setSelectedVibes((prev) =>
                        prev.includes(v.id) ? prev.filter((x) => x !== v.id) : [...prev, v.id]
                      )
                    }
                    className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition ${
                      active
                        ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {v.label}
                  </button>
                );
              })}
              <input
                type="text"
                value={customPrompt}
                onChange={(e) => setCustomPrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void runDiscover(customPrompt.trim() ? "ai" : "instant", true);
                  }
                }}
                placeholder="Optional nuance (e.g. waterfront cabins, smoky brisket, Fenway + breweries)..."
                className="flex-1 min-w-[220px] px-3 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
              />
            </div>

            {discoverErr && (
              <div className="p-2 rounded bg-rose-500/10 border border-rose-500/35 text-rose-300">
                {discoverErr}
              </div>
            )}
            {discoverRes?.warnings && discoverRes.warnings.length > 0 && (
              <div className="p-2 rounded bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
                {discoverRes.warnings.join(" | ")}
              </div>
            )}
          </div>

          {/* Seasonal & Calendar Radar */}
          {discoverRes?.seasonal_radar && discoverRes.seasonal_radar.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-[11px] text-slate-400 px-0.5">
                <span className="font-semibold text-slate-200 flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-amber-300" />
                  Seasonal &amp; Event Radar
                </span>
                <span>Click any destination to explore places or draft</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
                {discoverRes.seasonal_radar.map((deck) => (
                  <div
                    key={deck.id}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[10px] font-semibold">
                        {deck.season}
                      </span>
                    </div>
                    <div className="font-bold text-slate-100 text-[12px]">{deck.title}</div>
                    <p className="text-[11px] text-slate-400 leading-snug">{deck.summary}</p>
                    <div className="space-y-1 pt-1 border-t border-slate-800/80">
                      {deck.destinations.map((d) => (
                        <button
                          key={`${d.city}-${d.state}`}
                          type="button"
                          onClick={() => openExploreForCity(d.city, d.state, "dining")}
                          className="w-full text-left px-2 py-1 rounded bg-slate-900/70 hover:bg-slate-800 border border-slate-800 text-[11px] flex items-center justify-between gap-2"
                        >
                          <span className="text-sky-300 font-semibold shrink-0">
                            {d.city}, {d.state}
                          </span>
                          <span className="text-slate-400 truncate">{d.why}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Pitched Trips Grid */}
          {discoverLoading ? (
            <div className="py-10 text-center text-slate-400">
              Curating U.S. &amp; Canada trip matches from {homeCity}...
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {(discoverRes?.suggestions ?? []).map((s) => {
                const isSaved = bookmarkedIdeaKeys.has(
                  `${s.destination_city.toLowerCase()}|${s.destination_state.toLowerCase()}`
                );
                return (
                  <div
                    key={s.id}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between gap-3"
                  >
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-200 text-[10px] font-semibold">
                            {s.destination_city}, {s.destination_state}
                          </span>
                          {s.country === "CA" && (
                            <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-200 text-[10px]">
                              Canada
                            </span>
                          )}
                          <span className="text-[10px] text-slate-400">{s.target_season}</span>
                        </div>
                        <span className="text-emerald-300 font-bold text-[11px] shrink-0">
                          ~${Math.round(s.est_budget_usd).toLocaleString()} / {s.est_days}d
                        </span>
                      </div>

                      <div className="font-bold text-slate-100 text-[13.5px]">{s.title}</div>

                      {s.flight_note && (
                        <div className="inline-flex items-center gap-1.5 text-[11px] text-cyan-300">
                          {s.drive_hours != null && s.drive_hours <= 8 ? (
                            <Car className="w-3.5 h-3.5" />
                          ) : (
                            <Plane className="w-3.5 h-3.5" />
                          )}
                          {s.flight_note}
                        </div>
                      )}

                      {s.hook && <p className="text-[11.5px] text-slate-300 leading-snug">{s.hook}</p>}

                      {s.highlights.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {s.highlights.map((h) => (
                            <span
                              key={h}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300 text-[10.5px]"
                            >
                              {h}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="space-y-2 pt-2 border-t border-slate-800/80">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => startDraftModal(s)}
                          className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-semibold text-[11px]"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          Draft Trip
                        </button>
                        <button
                          type="button"
                          onClick={() => openExploreForCity(s.destination_city, s.destination_state)}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                        >
                          Dining &amp; Spots
                        </button>
                        <button
                          type="button"
                          onClick={() => openGuideForCity(s.destination_city, s.destination_state)}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                        >
                          Guide
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleSavePitchIdea(s)}
                          title="Save destination idea to Bucket List"
                          className={`p-1.5 rounded-lg border transition ${
                            isSaved
                              ? "bg-amber-500/20 border-amber-400 text-amber-200"
                              : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-400 hover:text-amber-200"
                          }`}
                        >
                          <Bookmark className="w-3.5 h-3.5" />
                        </button>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-slate-400">
                        {s.travel_links.google_flights && (
                          <a href={s.travel_links.google_flights} target="_blank" rel="noreferrer" className="hover:text-sky-300 inline-flex items-center gap-0.5">
                            Flights <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        )}
                        {s.travel_links.google_hotels && (
                          <a href={s.travel_links.google_hotels} target="_blank" rel="noreferrer" className="hover:text-cyan-300 inline-flex items-center gap-0.5">
                            Hotels <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        )}
                        {s.review_links.tripadvisor && (
                          <a href={s.review_links.tripadvisor} target="_blank" rel="noreferrer" className="hover:text-emerald-300 inline-flex items-center gap-0.5">
                            TripAdvisor <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        )}
                        {s.review_links.yelp && (
                          <a href={s.review_links.yelp} target="_blank" rel="noreferrer" className="hover:text-rose-300 inline-flex items-center gap-0.5">
                            Yelp <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ── SUB-TAB 2: PLACES & DINING ───────────────────────────────────────── */}
      {subTab === "places" && (
        <div className="space-y-4 text-xs">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5">
                {PLACE_CATEGORIES.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => {
                      setPlaceCategory(c.id);
                      void runPlacesSearch(placeLocInput, c.id, false);
                    }}
                    className={`px-3 py-1 rounded-lg border font-semibold transition ${
                      placeCategory === c.id
                        ? "bg-sky-500/20 border-sky-400 text-sky-200"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
              {placesRes && (
                <span className="px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[11px] text-cyan-300">
                  Source: {placesRes.source_used}
                </span>
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void runPlacesSearch(placeLocInput, placeCategory, true);
              }}
              className="grid grid-cols-1 sm:grid-cols-12 gap-2"
            >
              <div className="sm:col-span-4 flex items-center gap-1.5">
                <input
                  type="text"
                  list="wayfinder-na-cities"
                  value={placeLocInput}
                  onChange={(e) => setPlaceLocInput(e.target.value)}
                  placeholder="Any U.S. or Canadian city (e.g. Asheville, NC or Montreal, QC)"
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
                {activeTrip && (
                  <button
                    type="button"
                    onClick={() => {
                      const lbl = `${activeTrip.destination_city}, ${activeTrip.destination_state}`.replace(/, $/, "");
                      setPlaceLocInput(lbl);
                      void runPlacesSearch(lbl, placeCategory, false);
                    }}
                    className="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10.5px] text-sky-200 shrink-0"
                    title="Jump to active trip destination"
                  >
                    Active
                  </button>
                )}
              </div>

              <input
                type="text"
                value={placeQuery}
                onChange={(e) => setPlaceQuery(e.target.value)}
                placeholder="Keyword filter (e.g. tapas, rooftop, deep dish, sushi)..."
                className="sm:col-span-4 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />

              <select
                value={placeSort}
                onChange={(e) => setPlaceSort(e.target.value as "default" | "rating" | "reviews")}
                className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              >
                <option value="default">Sort: Relevance</option>
                <option value="rating">Sort: Top Rated</option>
                <option value="reviews">Sort: Most Reviewed</option>
              </select>

              <select
                value={targetDay}
                onChange={(e) => setTargetDay(Number(e.target.value))}
                className="sm:col-span-1 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              >
                {[1, 2, 3, 4, 5, 6, 7].map((d) => (
                  <option key={d} value={d}>D{d}</option>
                ))}
              </select>

              <button
                type="submit"
                disabled={placesLoading}
                className="sm:col-span-1 inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold disabled:opacity-50"
              >
                <Search className="w-3.5 h-3.5" />
                Go
              </button>
            </form>

            {placesErr && <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{placesErr}</div>}
            {placesRes?.warnings && placesRes.warnings.length > 0 && (
              <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
                {placesRes.warnings.join(" | ")}
              </div>
            )}
          </div>

          {placesLoading ? (
            <div className="py-10 text-center text-slate-400">
              Searching {placeCategory} highlights in {placeLocInput}...
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {sortedPlaces.map((p) => {
                const thumb = p.photo_ref ? getPlacePhotoUrl(p.photo_ref, 480) : "";
                const isSaved =
                  bookmarkedPlaceKeys.has(p.place_id) ||
                  bookmarkedPlaceKeys.has(`${p.name.toLowerCase()}|${activePlaceCity.city.toLowerCase()}`);
                const links = p.review_links ?? {};
                return (
                  <div
                    key={p.place_id}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col justify-between"
                  >
                    {thumb && (
                      <img
                        src={thumb}
                        alt={p.name}
                        className="w-full h-32 object-cover bg-slate-900 border-b border-slate-800"
                        onError={(e) => {
                          e.currentTarget.style.display = "none";
                        }}
                      />
                    )}
                    <div className="p-3.5 flex-1 flex flex-col justify-between gap-2.5">
                      <div className="space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <span className="px-2 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-violet-200 text-[10px] font-semibold">
                            {p.category}
                          </span>
                          {p.rating != null && (
                            <span className="inline-flex items-center gap-1 text-amber-300 font-bold text-[11px]">
                              <Star className="w-3 h-3 fill-amber-300" />
                              {p.rating.toFixed(1)}
                              {p.review_count ? <span className="text-slate-400 font-normal">({p.review_count})</span> : null}
                            </span>
                          )}
                        </div>

                        <div className="font-bold text-slate-100 text-[13px] flex items-center gap-2">
                          <span>{p.name}</span>
                          {p.price_tier && <span className="text-emerald-300 text-[11px]">{p.price_tier}</span>}
                        </div>
                        {p.address && <div className="text-[11px] text-slate-400">{p.address}</div>}
                        {p.attributes && p.attributes.length > 0 && (
                          <div className="flex flex-wrap gap-1">
                            {p.attributes.slice(0, 4).map((a) => (
                              <span key={a} className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300 text-[10px]">
                                {a}
                              </span>
                            ))}
                          </div>
                        )}
                        {p.summary && <p className="text-[11px] text-slate-300 leading-snug">{p.summary}</p>}
                        {p.hours_summary && <div className="text-[10px] text-cyan-300">{p.hours_summary}</div>}
                      </div>

                      <div className="space-y-2 pt-1.5 border-t border-slate-800/80">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setDrawerPlace(p)}
                            className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-semibold text-[11px]"
                          >
                            <Sparkles className="w-3.5 h-3.5" />
                            Reviews &amp; Intel
                          </button>
                          {activeTrip && (
                            <button
                              type="button"
                              disabled={Boolean(addedPlaceIds[p.place_id])}
                              onClick={() => void handleAddPlaceToActiveTrip(p)}
                              className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px] disabled:opacity-60"
                            >
                              <Plus className="w-3.5 h-3.5" />
                              {addedPlaceIds[p.place_id] ? `Day ${targetDay} ✓` : `Day ${targetDay}`}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void handleTogglePlaceBookmark(p)}
                            title={isSaved ? "Remove from Bucket List" : "Save to Bucket List"}
                            className={`p-1.5 rounded-lg border transition ${
                              isSaved
                                ? "bg-amber-500/20 border-amber-400 text-amber-200"
                                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-400 hover:text-amber-200"
                            }`}
                          >
                            <Bookmark className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-slate-400">
                          {links.yelp && (
                            <a href={links.yelp} target="_blank" rel="noreferrer" className="hover:text-rose-300 inline-flex items-center gap-0.5">
                              Yelp <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                          {links.tripadvisor && (
                            <a href={links.tripadvisor} target="_blank" rel="noreferrer" className="hover:text-emerald-300 inline-flex items-center gap-0.5">
                              TripAdvisor <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                          {links.opentable && (
                            <a href={links.opentable} target="_blank" rel="noreferrer" className="hover:text-red-300 inline-flex items-center gap-0.5">
                              OpenTable <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                          {links.resy && (
                            <a href={links.resy} target="_blank" rel="noreferrer" className="hover:text-amber-300 inline-flex items-center gap-0.5">
                              Resy <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                          {links.google_maps && (
                            <a href={links.google_maps} target="_blank" rel="noreferrer" className="hover:text-sky-300 inline-flex items-center gap-0.5">
                              Maps <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ── SUB-TAB 3: GUIDES & NATIONAL PARKS ───────────────────────────────── */}
      {subTab === "guides" && (
        <div className="space-y-4 text-xs">
          {/* Wikivoyage Destination Guide */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-cyan-400" />
                City Guide (Wikivoyage &amp; Local Sections)
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void loadGuide(guideCityInput, true);
                }}
                className="flex items-center gap-2"
              >
                <input
                  type="text"
                  list="wayfinder-na-cities"
                  value={guideCityInput}
                  onChange={(e) => setGuideCityInput(e.target.value)}
                  placeholder="City, State/Province..."
                  className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
                <button
                  type="submit"
                  disabled={guideLoading}
                  className="px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50"
                >
                  {guideLoading ? "Loading..." : "Load Guide"}
                </button>
              </form>
            </div>

            {guideErr && <div className="text-rose-300">{guideErr}</div>}

            {guide && (
              <div className="space-y-3 pt-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {guide.sections.map((sec, idx) => (
                      <button
                        key={sec.heading}
                        type="button"
                        onClick={() => setActiveGuideSection(idx)}
                        className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                          activeGuideSection === idx
                            ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                            : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {sec.heading}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-2 text-[11px] text-slate-400">
                    <span>Source: {guide.source}</span>
                    {guide.url && (
                      <a href={guide.url} target="_blank" rel="noreferrer" className="text-sky-300 hover:underline inline-flex items-center gap-1">
                        Open {guide.source} <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>

                {guide.sections[activeGuideSection] ? (
                  <div className="p-3.5 rounded-lg bg-slate-950/75 border border-slate-800 text-slate-300 leading-relaxed whitespace-pre-line">
                    {guide.sections[activeGuideSection].content}
                  </div>
                ) : (
                  <div className="text-slate-400">{guide.summary}</div>
                )}
              </div>
            )}
          </div>

          {/* National Parks Explorer (U.S. + Canada) */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
                <Mountain className="w-4 h-4 text-emerald-400" />
                National Parks Explorer (U.S. &amp; Canada)
              </div>
              {parksRes && (
                <span className="px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[11px] text-emerald-300">
                  {parksRes.source}
                </span>
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void loadParks(true);
              }}
              className="grid grid-cols-1 sm:grid-cols-6 gap-2"
            >
              <input
                type="text"
                maxLength={4}
                value={parkState}
                onChange={(e) => setParkState(e.target.value.toUpperCase())}
                placeholder="State / Prov (e.g. UT, AB)"
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 uppercase font-mono"
              />
              <input
                type="text"
                value={parkQuery}
                onChange={(e) => setParkQuery(e.target.value)}
                placeholder="Search park or highlight (e.g. Dunes, Smoky, Glacier)..."
                className="sm:col-span-4 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />
              <button
                type="submit"
                disabled={parksLoading}
                className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
              >
                {parksLoading ? "Searching..." : "Filter Parks"}
              </button>
            </form>

            {parksRes?.warnings && parksRes.warnings.length > 0 && (
              <div className="p-2 rounded bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
                {parksRes.warnings.join(" | ")}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {(parksRes?.parks ?? []).map((pk: ParkItem) => (
                <div key={pk.park_code} className="bg-slate-950/75 border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5">
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[10px] font-semibold">
                        {pk.states} · {pk.designation}
                      </span>
                      {pk.best_months && (
                        <span className="text-[10px] text-amber-300">{pk.best_months}</span>
                      )}
                    </div>
                    <div className="font-bold text-slate-100 text-[13px]">{pk.full_name}</div>
                    <p className="text-[11px] text-slate-300 leading-snug">{pk.description}</p>
                    {pk.highlights.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {pk.highlights.slice(0, 3).map((h) => (
                          <span key={h} className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300 text-[10px]">
                            {h}
                          </span>
                        ))}
                      </div>
                    )}
                    {pk.alerts.length > 0 && (
                      <div className="p-2 rounded bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[10.5px] space-y-0.5">
                        <div className="font-semibold flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3" />
                          {pk.alerts[0].title}
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-slate-800/80">
                    <button
                      type="button"
                      onClick={() =>
                        startDraftModal({
                          title: `${pk.full_name} Trip`,
                          destination_city: pk.full_name.replace(" National Park", "").replace(" (Canada)", ""),
                          destination_state: pk.states.split(",")[0].trim(),
                          country: pk.country,
                          lat: pk.lat,
                          lon: pk.lon,
                          airport: "",
                          vibes: ["parks", "outdoors"],
                          highlights: pk.highlights,
                          hook: pk.description,
                          est_days: 4,
                          est_budget_usd: 1750,
                        })
                      }
                      className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-semibold text-[11px]"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Draft Park Trip
                    </button>
                    {pk.url && (
                      <a href={pk.url} target="_blank" rel="noreferrer" className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px] inline-flex items-center gap-1">
                        Official <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                    {pk.alltrails_url && (
                      <a href={pk.alltrails_url} target="_blank" rel="noreferrer" className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-300 text-[11px] inline-flex items-center gap-1">
                        Trails <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── SUB-TAB 4: BUCKET LIST ───────────────────────────────────────────── */}
      {subTab === "bucket" && (
        <div className="space-y-4 text-xs">
          {/* Bucket List Populator Bar: Starter Packs + AI Builder + Manual Add */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-amber-300" />
                  Bucket List Populator
                </div>
                <p className="text-[11px] text-slate-400">
                  1-click themed U.S. &amp; Canada starter packs, AI ideas tailored away from places you&apos;ve visited, or add your own.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowManualIdea(false);
                    setShowAiBuilder((v) => !v);
                  }}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold transition ${
                    showAiBuilder
                      ? "bg-violet-500/25 border-violet-400 text-violet-100"
                      : "bg-violet-500/15 hover:bg-violet-500/25 border-violet-500/40 text-violet-200"
                  }`}
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  AI Bucket Builder
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowAiBuilder(false);
                    setShowManualIdea((v) => !v);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Idea
                </button>
              </div>
            </div>

            {/* 5 Curated 1-Click Starter Packs */}
            {packs.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
                {packs.map((pk) => {
                  const isBusy = applyingPackId === pk.id;
                  const allAdded = pk.already_added_ideas >= pk.idea_count && pk.idea_count > 0;
                  return (
                    <button
                      key={pk.id}
                      type="button"
                      disabled={isBusy}
                      onClick={() => void handleApplyPack(pk.id)}
                      title={`${pk.description} (${pk.preview_cities.join(" · ")})`}
                      className={`text-left p-2.5 rounded-lg border transition flex flex-col justify-between gap-1.5 ${
                        allAdded
                          ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
                          : "bg-slate-950/75 hover:bg-slate-900 border-slate-800 hover:border-amber-400/50 text-slate-200"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-1">
                        <span className="font-semibold text-[11.5px] leading-snug">{pk.name}</span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300 shrink-0">
                          {isBusy ? "..." : allAdded ? "Added" : `+${pk.idea_count + pk.place_count}`}
                        </span>
                      </div>
                      <div className="text-[10px] text-slate-400 truncate">
                        {pk.preview_cities.join(" · ")}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {bucketNotice && (
              <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-200 flex items-center justify-between gap-2">
                <span>{bucketNotice}</span>
                <button type="button" onClick={() => setBucketNotice(null)} className="text-emerald-300 hover:text-white">
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
            {bucketErr && (
              <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300 flex items-center justify-between gap-2">
                <span>{bucketErr}</span>
                <button type="button" onClick={() => setBucketErr(null)} className="text-rose-300 hover:text-white">
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {/* Collapsible AI Bucket List Generator */}
            {showAiBuilder && (
              <div className="p-3.5 rounded-xl bg-slate-950/85 border border-violet-500/35 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-violet-200">
                    Generate Tailored Bucket Ideas (Automatically Skips Visited Scrapbook &amp; Existing Cities)
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {[
                    "Fall foliage drives + great local dining",
                    "Long weekend MLB ballpark + craft breweries",
                    "Scenic lakeshore & mountain towns",
                    "Hidden-gem Canadian food cities",
                  ].map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => {
                        setAiBucketPrompt(preset);
                        void handleGenerateBucketIdeas(preset);
                      }}
                      className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[11px]"
                    >
                      {preset}
                    </button>
                  ))}
                </div>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void handleGenerateBucketIdeas();
                  }}
                  className="flex flex-wrap gap-2"
                >
                  <input
                    type="text"
                    value={aiBucketPrompt}
                    onChange={(e) => setAiBucketPrompt(e.target.value)}
                    placeholder="Describe your ideal trips (e.g. cozy coastal New England towns with lobster + lighthouses)..."
                    className="flex-1 min-w-[240px] px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <button
                    type="submit"
                    disabled={aiGenerating}
                    className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-semibold disabled:opacity-50"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    {aiGenerating ? "Generating..." : "Generate 5 Ideas"}
                  </button>
                </form>

                {aiBucketResult && (
                  <div className="space-y-3 pt-2 border-t border-slate-800">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] text-slate-400">
                        Generated {aiBucketResult.ideas.length} ideas &amp; {aiBucketResult.places.length} spots · Model: {aiBucketResult.model}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleSaveAllGenerated()}
                        className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold text-[11px]"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Save All to Bucket List
                      </button>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                      {aiBucketResult.ideas.map((g) => {
                        const key = `idea:${g.destination_city}|${g.title}`;
                        const saved = Boolean(savedGeneratedKeys[key]);
                        return (
                          <div key={key} className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex flex-col justify-between gap-2">
                            <div className="space-y-1">
                              <div className="flex items-center justify-between gap-2">
                                <span className="px-2 py-0.5 rounded bg-sky-500/15 text-sky-200 text-[10px] font-semibold">
                                  {g.destination_city}, {g.destination_state}
                                </span>
                                <span className="text-emerald-300 text-[10.5px] font-semibold">
                                  ~${Math.round(g.est_budget_usd).toLocaleString()} · {g.est_days}d
                                </span>
                              </div>
                              <div className="font-bold text-slate-100">{g.title}</div>
                              {g.flight_note && <div className="text-[10.5px] text-cyan-300">{g.flight_note}</div>}
                              {g.hook && <p className="text-[11px] text-slate-300 leading-snug">{g.hook}</p>}
                            </div>
                            <button
                              type="button"
                              disabled={saved}
                              onClick={() => void handleSaveGeneratedIdea(g)}
                              className={`w-full py-1 rounded-md text-[11px] font-semibold border ${
                                saved
                                  ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                                  : "bg-slate-800 hover:bg-amber-500/20 border-slate-700 text-amber-200"
                              }`}
                            >
                              {saved ? "✓ Saved to Bucket List" : "+ Save Idea"}
                            </button>
                          </div>
                        );
                      })}
                    </div>

                    {aiBucketResult.places.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold text-slate-300">
                          Must-Eat Spots &amp; Highlights ({aiBucketResult.places.length})
                        </div>
                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                          {aiBucketResult.places.map((p) => {
                            const key = `place:${p.name}|${p.destination_city}`;
                            const saved = Boolean(savedGeneratedKeys[key]);
                            return (
                              <div key={key} className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 flex flex-col justify-between gap-1.5">
                                <div>
                                  <div className="font-semibold text-slate-100">
                                    {p.name} <span className="text-slate-400 font-normal">({p.destination_city})</span>
                                  </div>
                                  <div className="text-[10.5px] text-slate-400 leading-snug">{p.summary}</div>
                                </div>
                                <button
                                  type="button"
                                  disabled={saved}
                                  onClick={() => void handleSaveGeneratedPlace(p)}
                                  className={`py-1 rounded text-[10.5px] font-semibold border ${
                                    saved
                                      ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                                      : "bg-slate-800 hover:bg-sky-500/20 border-slate-700 text-sky-200"
                                  }`}
                                >
                                  {saved ? "✓ Saved Spot" : "+ Save Spot"}
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Collapsible Manual + Add Idea Form */}
            {showManualIdea && (
              <form
                onSubmit={handleCreateManualIdea}
                className="p-3.5 rounded-xl bg-slate-950/85 border border-sky-500/35 space-y-2.5"
              >
                <div className="font-semibold text-sky-200">Add a Destination to Your Bucket List</div>
                <div className="grid grid-cols-1 sm:grid-cols-6 gap-2">
                  <input
                    type="text"
                    required
                    list="wayfinder-na-cities"
                    value={manualCity}
                    onChange={(e) => handleManualCityInput(e.target.value)}
                    placeholder="City (e.g. Savannah, GA)"
                    className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <input
                    type="text"
                    value={manualState}
                    onChange={(e) => setManualState(e.target.value.toUpperCase())}
                    placeholder="ST / Prov"
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 uppercase font-mono"
                  />
                  <input
                    type="text"
                    value={manualTitle}
                    onChange={(e) => setManualTitle(e.target.value)}
                    placeholder="Trip title (optional)"
                    className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <select
                    value={manualPriority}
                    onChange={(e) => setManualPriority(e.target.value as "next_up" | "someday")}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  >
                    <option value="next_up">Priority: Next Up</option>
                    <option value="someday">Priority: Someday</option>
                  </select>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-6 gap-2">
                  <input
                    type="text"
                    value={manualSeason}
                    onChange={(e) => setManualSeason(e.target.value)}
                    placeholder="Target season"
                    className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <input
                    type="number"
                    min={1}
                    max={21}
                    value={manualDays}
                    onChange={(e) => setManualDays(Number(e.target.value))}
                    placeholder="Days"
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <input
                    type="number"
                    min={0}
                    step={100}
                    value={manualBudget}
                    onChange={(e) => setManualBudget(Number(e.target.value))}
                    placeholder="Est $"
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <input
                    type="text"
                    value={manualHook}
                    onChange={(e) => setManualHook(e.target.value)}
                    placeholder="Why go? (notes, target games, restaurants)"
                    className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowManualIdea(false)}
                    className="px-3 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={savingManualIdea}
                    className="px-4 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
                  >
                    {savingManualIdea ? "Saving..." : "Save to Bucket List"}
                  </button>
                </div>
              </form>
            )}
          </div>

          {/* Saved Destination Ideas */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
                <Compass className="w-4 h-4 text-amber-300" />
                Saved Trip Ideas ({filteredBucketIdeas.length})
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {([
                  { id: "all", label: `All (${bucketIdeaCounts.all})` },
                  { id: "next_up", label: `Next Up (${bucketIdeaCounts.next_up})` },
                  { id: "someday", label: `Someday (${bucketIdeaCounts.someday})` },
                  { id: "visited", label: `Visited (${bucketIdeaCounts.visited})` },
                ] as const).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setBucketPriorityFilter(f.id)}
                    className={`px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
                      bucketPriorityFilter === f.id
                        ? "bg-amber-500/20 border-amber-400 text-amber-200"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {filteredBucketIdeas.length === 0 ? (
              <p className="text-slate-400">
                No ideas in this filter yet — load a Starter Pack above, ask the AI Bucket Builder, or click bookmark in Trip Finder.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                {filteredBucketIdeas.map((idea: TripIdeaRecord) => {
                  const isVisited = idea.priority === "visited";
                  const isNextUp = idea.priority === "next_up";
                  const isVisiting = visitingIdeaId === idea.id;

                  return (
                    <div
                      key={idea.id}
                      className={`bg-slate-950/75 border rounded-xl p-3.5 flex flex-col justify-between gap-2.5 ${
                        isVisited ? "border-emerald-500/35 opacity-85" : "border-slate-800"
                      }`}
                    >
                      <div className="space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-200 text-[10px] font-semibold">
                              {idea.destination_city}
                              {idea.destination_state ? `, ${idea.destination_state}` : ""}
                            </span>
                            {isVisited ? (
                              <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[10px] font-semibold">
                                ✓ Visited
                              </span>
                            ) : (
                              <button
                                type="button"
                                onClick={() => void handleCyclePriority(idea)}
                                title="Toggle Next Up / Someday"
                                className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${
                                  isNextUp
                                    ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                                    : "bg-slate-900 border-slate-700 text-slate-400 hover:text-amber-200"
                                }`}
                              >
                                {isNextUp ? "Next Up" : "Someday"}
                              </button>
                            )}
                          </div>
                          <span className="text-emerald-300 font-bold text-[11px]">
                            ~${Math.round(idea.est_budget_usd).toLocaleString()} · {idea.est_days}d
                          </span>
                        </div>
                        <div className="font-bold text-slate-100 text-[13px]">{idea.title}</div>
                        {idea.target_season && (
                          <div className="text-[10.5px] text-amber-300/90">Best: {idea.target_season}</div>
                        )}
                        {idea.flight_note && <div className="text-[11px] text-cyan-300">{idea.flight_note}</div>}
                        {idea.hook && <p className="text-[11px] text-slate-300 leading-snug">{idea.hook}</p>}
                      </div>

                      {isVisiting && (
                        <form
                          onSubmit={(e) => void handleMarkIdeaVisited(e, idea)}
                          className="p-2.5 rounded-lg bg-slate-900 border border-emerald-500/40 space-y-2"
                        >
                          <div className="text-[11px] font-semibold text-emerald-200">
                            Log into Scrapbook &amp; Pin Map
                          </div>
                          <div className="grid grid-cols-2 gap-1.5">
                            <input
                              type="month"
                              value={visitMonthYear}
                              onChange={(e) => setVisitMonthYear(e.target.value)}
                              className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                            />
                            <div className="flex items-center gap-0.5 px-2 py-1 rounded bg-slate-950 border border-slate-700">
                              {[1, 2, 3, 4, 5].map((s) => (
                                <button key={s} type="button" onClick={() => setVisitRating(s)}>
                                  <Star
                                    className={`w-3 h-3 ${
                                      s <= visitRating ? "text-amber-300 fill-amber-300" : "text-slate-700"
                                    }`}
                                  />
                                </button>
                              ))}
                            </div>
                          </div>
                          <input
                            type="text"
                            value={visitMeal}
                            onChange={(e) => setVisitMeal(e.target.value)}
                            placeholder="Favorite meal (optional)"
                            className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                          />
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => setVisitingIdeaId(null)}
                              className="px-2 py-1 rounded bg-slate-800 text-slate-300 text-[10.5px]"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={savingVisit}
                              className="px-2.5 py-1 rounded bg-emerald-500 text-slate-950 font-semibold text-[10.5px]"
                            >
                              {savingVisit ? "Saving..." : "Log to Scrapbook"}
                            </button>
                          </div>
                        </form>
                      )}

                      <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-slate-800/80">
                        <button
                          type="button"
                          onClick={() => startDraftModal(idea)}
                          className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-semibold text-[11px]"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          Draft Trip
                        </button>
                        {!isVisited && (
                          <button
                            type="button"
                            onClick={() => setVisitingIdeaId(isVisiting ? null : idea.id)}
                            className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-emerald-500/15 border border-slate-700 text-emerald-300 text-[11px]"
                            title="Log this city into Prior Trips Scrapbook"
                          >
                            Been There
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => openExploreForCity(idea.destination_city, idea.destination_state)}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                        >
                          Places
                        </button>
                        <button
                          type="button"
                          onClick={() => void tripsApi.deleteIdea(idea.id).then(loadBucket)}
                          className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300"
                          title="Remove saved idea"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Saved Restaurants, Bars & Spots */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="font-bold text-slate-100 text-sm flex items-center gap-2">
              <MapPin className="w-4 h-4 text-sky-400" />
              Saved Spots &amp; Dining ({bucket.places.length})
            </div>

            {bucket.places.length === 0 ? (
              <p className="text-slate-400">
                No saved restaurants or attractions yet — bookmark any spot in Places &amp; Dining or from its Reviews &amp; Intel drawer.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                {bucket.places.map((sp: SavedPlaceRecord) => (
                  <div key={sp.id} className="bg-slate-950/75 border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5">
                    <div className="space-y-1">
                      <div className="flex items-start justify-between gap-2">
                        <span className="px-2 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-violet-200 text-[10px] font-semibold">
                          {sp.destination_city || sp.category}
                          {sp.destination_state ? `, ${sp.destination_state}` : ""}
                        </span>
                        {sp.rating != null && (
                          <span className="inline-flex items-center gap-1 text-amber-300 font-bold text-[11px]">
                            <Star className="w-3 h-3 fill-amber-300" />
                            {sp.rating.toFixed(1)}
                          </span>
                        )}
                      </div>
                      <div className="font-bold text-slate-100 text-[13px]">
                        {sp.name} {sp.price_tier ? <span className="text-emerald-300 text-[11px]">{sp.price_tier}</span> : null}
                      </div>
                      {sp.summary && <p className="text-[11px] text-slate-300 leading-snug">{sp.summary}</p>}
                      {sp.address && <div className="text-[10.5px] text-slate-400">{sp.address}</div>}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-slate-800/80">
                      {activeTrip && (
                        <button
                          type="button"
                          onClick={() => void handleAddPlaceToActiveTrip(sp)}
                          className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px]"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          Add to Day {targetDay}
                        </button>
                      )}
                      {sp.review_links?.yelp && (
                        <a href={sp.review_links.yelp} target="_blank" rel="noreferrer" className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]">
                          Yelp
                        </a>
                      )}
                      {sp.review_links?.tripadvisor && (
                        <a href={sp.review_links.tripadvisor} target="_blank" rel="noreferrer" className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]">
                          TA
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => void tripsApi.deleteSavedPlace(sp.id).then(loadBucket)}
                        className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300"
                        title="Remove saved spot"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <PlaceDetailDrawer
        place={drawerPlace}
        city={activePlaceCity.city}
        stateCode={activePlaceCity.state}
        targetDay={targetDay}
        hasActiveTrip={Boolean(activeTrip)}
        isBookmarked={
          drawerPlace
            ? bookmarkedPlaceKeys.has(drawerPlace.place_id) ||
              bookmarkedPlaceKeys.has(`${drawerPlace.name.toLowerCase()}|${activePlaceCity.city.toLowerCase()}`)
            : false
        }
        onClose={() => setDrawerPlace(null)}
        onAddToTrip={(p) => void handleAddPlaceToActiveTrip(p)}
        onToggleBookmark={(p) => void handleTogglePlaceBookmark(p)}
      />
    </div>
  );
};
