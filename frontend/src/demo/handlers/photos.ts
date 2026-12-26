import type {
  PhotoAlbum,
  PhotoDuplicatesResponse,
  PhotoEditRecipe,
  PhotoFacetsResponse,
  PhotoFolderNode,
  PhotoItem,
  PhotoLibraryStats,
  PhotoListResponse,
  PhotoMemoriesResponse,
  PhotoPeopleResponse,
  PlacesExploreResponse,
  SubjectsExploreResponse,
  TimelineBucket,
  TripPhotoMatchesResponse,
} from "../../apps/photos/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface DarkroomDemoState {
  items: PhotoItem[];
  albums: Array<PhotoAlbum & { item_ids: number[] }>;
  library_root: string;
  auto_trash_on_scan: boolean;
}

function makePhoto(
  id: number,
  filename: string,
  captured_date: string,
  camera_model: string,
  location_label: string,
  lat: number,
  lon: number,
  ai_scene: string,
  rating: number,
  favorite: boolean,
  caption: string
): PhotoItem {
  const ym = captured_date.slice(0, 7);
  const md = captured_date.slice(5, 10);
  return {
    id,
    rel_path: `${ym}/${filename}`,
    filename,
    ext: ".jpg",
    media_type: "photo",
    folder_rel: ym,
    sha256: `demo-sha-${id}`,
    dhash: `demo-dhash-${id}`,
    sharpness: 92 - id,
    file_size: 4_200_000 + id * 150_000,
    width: 800,
    height: 540,
    captured_at: `${captured_date}T17:30:00`,
    captured_date,
    year_month: ym,
    month_day: md,
    camera_make: "Fujifilm",
    camera_model,
    lens_model: "XF 23mm f/1.4",
    focal_length_mm: 23,
    aperture: 2.8,
    shutter_speed: "1/250",
    iso: 200,
    gps_lat: lat,
    gps_lon: lon,
    location_label,
    palette: ["#0ea5e9", "#1e293b", "#f59e0b"],
    rating,
    flag: favorite ? "pick" : "unflagged",
    favorite,
    user_tags: [ai_scene],
    notes: "",
    ai_caption: caption,
    ai_tags: [ai_scene, "sample"],
    ocr_text: "",
    ai_scene,
    ai_model: "credenza-demo-vision",
    ai_analyzed_at: nowIso(),
    has_edits: false,
    edit_recipe: {},
    ai_interaction_id: "",
    trashed: false,
    thumb_version: 1,
    created_at: nowIso(),
    updated_at: nowIso(),
  };
}

function buildInitialDarkroomState(): DarkroomDemoState {
  const now = nowIso();
  const items: PhotoItem[] = [
    makePhoto(1, "acadia_overlook.jpg", "2026-10-14", "X-T5", "Bar Harbor, ME", 44.3876, -68.2039, "landscape", 5, true, "Granite headland above Frenchman Bay in crisp twilight."),
    makePhoto(2, "charles_dusk.jpg", "2026-10-08", "X-T5", "Boston, MA", 42.3554, -71.0765, "cityscape", 5, true, "Warm dusk reflections across the Charles River basin."),
    makePhoto(3, "alpine_mist.jpg", "2026-09-22", "X100VI", "North Cascades, WA", 48.7718, -121.2985, "mountains", 4, true, "Morning cloud inversion drifting across evergreen ridges."),
    makePhoto(4, "solstice_canyon.jpg", "2026-08-19", "X-T5", "Moab, UT", 38.5733, -109.5498, "desert", 5, false, "Sandstone rim lit by late afternoon desert sun."),
    makePhoto(5, "jazz_quartet.jpg", "2026-08-05", "X100VI", "Chicago, IL", 41.8924, -87.634, "nightlife", 4, false, "Stage lighting during late-night acoustic set."),
    makePhoto(6, "wrigley_morning.jpg", "2026-07-28", "X100VI", "Chicago, IL", 41.9484, -87.6553, "sports", 5, true, "Sunbeams hitting classic ivy walls before first pitch."),
    makePhoto(7, "north_shore_light.jpg", "2026-07-11", "X-T5", "Gloucester, MA", 42.6159, -70.662, "coast", 4, false, "Atlantic swell breaking near coastal granite point."),
    makePhoto(8, "espresso_study.jpg", "2026-06-29", "X100VI", "Boston, MA", 42.3496, -71.0793, "studio", 4, true, "Warm morning light across freshly pulled pour-over study."),
  ];
  return {
    items,
    albums: [
      { id: 1, name: "New England Autumn", description: "Coastal & foliage favorites", cover_photo_id: 1, item_count: 3, item_ids: [1, 2, 7], created_at: now, updated_at: now },
      { id: 2, name: "Chicago Weekend", description: "Wrigley & jazz club frames", cover_photo_id: 6, item_count: 2, item_ids: [5, 6], created_at: now, updated_at: now },
    ],
    library_root: "demo://sample-photo-vault",
    auto_trash_on_scan: false,
  };
}

function getPhotosState(): DarkroomDemoState {
  return loadSlice("darkroom", buildInitialDarkroomState);
}

function savePhotosState(st: DarkroomDemoState): void {
  saveSlice("darkroom", st);
}

function computeStats(st: DarkroomDemoState): PhotoLibraryStats {
  const active = st.items.filter((i) => !i.trashed);
  return {
    configured_root: st.library_root,
    active_root: st.library_root,
    using_fallback_root: false,
    total_items: active.length,
    photo_count: active.length,
    raw_count: 0,
    video_count: 0,
    favorite_count: active.filter((i) => i.favorite).length,
    edited_count: active.filter((i) => i.has_edits).length,
    creations_count: 0,
    geotagged_count: active.filter((i) => i.gps_lat != null).length,
    analyzed_count: active.length,
    trashed_count: st.items.filter((i) => i.trashed).length,
    on_this_day_count: 1,
    album_count: st.albums.length,
    total_bytes: active.reduce((s, i) => s + i.file_size, 0),
    auto_trash_on_scan: st.auto_trash_on_scan,
  };
}

export function handlePhotosDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/photos/")) return undefined;

  const st = getPhotosState();

  if (path === "/api/photos/status") return computeStats(st);
  if (path === "/api/photos/settings") {
    if (method === "PUT") {
      const p = body as { photos_library_root?: string; auto_trash_on_scan?: boolean };
      if (p.photos_library_root) st.library_root = p.photos_library_root;
      if (p.auto_trash_on_scan !== undefined) st.auto_trash_on_scan = p.auto_trash_on_scan;
      savePhotosState(st);
    }
    return computeStats(st);
  }

  if (path === "/api/photos/scan" || path === "/api/photos/scan/status") {
    return { running: false, phase: "idle", total_candidates: st.items.length, processed: st.items.length, scanned: st.items.length, added: 0, updated: 0, moved: 0, unchanged: st.items.length, removed: 0, orphan_thumbs_removed: 0, total: st.items.length, eta_sec: 0 };
  }

  if (path === "/api/photos/facets") {
    const active = st.items.filter((i) => !i.trashed);
    const camMap = new Map<string, number>();
    const locMap = new Map<string, number>();
    for (const it of active) {
      camMap.set(it.camera_model, (camMap.get(it.camera_model) || 0) + 1);
      locMap.set(it.location_label, (locMap.get(it.location_label) || 0) + 1);
    }
    return {
      cameras: Array.from(camMap.entries()).map(([value, count]) => ({ value, label: value, count })),
      locations: Array.from(locMap.entries()).map(([value, count]) => ({ value, label: value, count })),
      flags: { pick: active.filter((i) => i.flag === "pick").length, reject: active.filter((i) => i.flag === "reject").length },
      media_types: { photo: active.length },
      no_gps_count: 0,
      no_exif_camera_count: 0,
      trashed_count: st.items.filter((i) => i.trashed).length,
    } as PhotoFacetsResponse;
  }

  if (path === "/api/photos/timeline-buckets") {
    const active = st.items.filter((i) => !i.trashed);
    const map = new Map<string, number>();
    for (const it of active) map.set(it.year_month, (map.get(it.year_month) || 0) + 1);
    return Array.from(map.entries()).map(([ym, count]) => ({ year_month: ym, year: ym.slice(0, 4), month: ym.slice(5, 7), count })) as TimelineBucket[];
  }

  if (path === "/api/photos/folders") {
    const active = st.items.filter((i) => !i.trashed);
    const map = new Map<string, number>();
    for (const it of active) map.set(it.folder_rel, (map.get(it.folder_rel) || 0) + 1);
    return Array.from(map.entries()).map(([folder_rel, count]) => ({ folder_rel, label: folder_rel, count })) as PhotoFolderNode[];
  }

  if (path === "/api/photos/items") {
    const trashed = query.get("trashed") === "true";
    const fav = query.get("favorites_only") === "true";
    const q = (query.get("q") || "").toLowerCase();
    const albumId = query.get("album_id") ? Number(query.get("album_id")) : null;
    const album = albumId ? st.albums.find((a) => a.id === albumId) : null;

    const list = st.items.filter((i) => {
      if (i.trashed !== trashed) return false;
      if (fav && !i.favorite) return false;
      if (album && !album.item_ids.includes(i.id)) return false;
      if (q && !i.filename.toLowerCase().includes(q) && !i.location_label.toLowerCase().includes(q) && !i.ai_caption.toLowerCase().includes(q)) return false;
      return true;
    });
    return { items: list, total: list.length, offset: 0, limit: 200, has_more: false } as PhotoListResponse;
  }

  const recipeMatch = path.match(/^\/api\/photos\/items\/(\d+)\/recipe$/);
  if (recipeMatch && method === "PUT") {
    const pid = Number(recipeMatch[1]);
    const item = st.items.find((i) => i.id === pid);
    if (item) {
      item.edit_recipe = body as Partial<PhotoEditRecipe>;
      item.has_edits = true;
      item.thumb_version += 1;
      item.updated_at = nowIso();
      savePhotosState(st);
      return item;
    }
  }

  const facesMatch = path.match(/^\/api\/photos\/items\/(\d+)\/faces$/);
  if (facesMatch) return { faces: [] };

  const itemMatch = path.match(/^\/api\/photos\/items\/(\d+)$/);
  if (itemMatch) {
    const pid = Number(itemMatch[1]);
    const item = st.items.find((i) => i.id === pid) ?? st.items[0];
    if (method === "PATCH") {
      Object.assign(item, body as Partial<PhotoItem>, { updated_at: nowIso() });
      savePhotosState(st);
    }
    return item;
  }

  if (path === "/api/photos/items/batch" && method === "POST") {
    const p = body as {
      photo_ids?: number[];
      ids?: number[];
      action?: string;
      favorite?: boolean;
      rating?: number;
      flag?: string;
      trash_reason?: string;
      patch?: Partial<PhotoItem>;
    };
    const ids = p.photo_ids || p.ids || [];
    const act = (p.action || "update").toLowerCase();
    let affected = 0;
    for (const id of ids) {
      const it = st.items.find((x) => x.id === id);
      if (!it) continue;
      if (act === "trash") {
        it.trashed = true;
        it.trash_reason = p.trash_reason || "";
      } else if (act === "restore") {
        it.trashed = false;
        it.trash_reason = "";
        it.auto_cull_exempt = true;
      } else if (act === "exempt_cull") {
        it.auto_cull_exempt = true;
      } else {
        if (p.favorite !== undefined) it.favorite = p.favorite;
        if (p.rating !== undefined) it.rating = p.rating;
        if (p.flag !== undefined) it.flag = p.flag;
        if (p.patch) Object.assign(it, p.patch);
      }
      it.updated_at = nowIso();
      affected += 1;
    }
    savePhotosState(st);
    return { ok: true, action: act, affected, updated: affected };
  }

  if (path === "/api/photos/albums") {
    if (method === "POST") {
      const p = body as { name: string; description?: string };
      const created = { id: nextNumericId(st.albums, 1), name: p.name, description: p.description || "", cover_photo_id: 1, item_count: 0, item_ids: [], created_at: nowIso(), updated_at: nowIso() };
      st.albums.push(created);
      savePhotosState(st);
      return created;
    }
    return st.albums;
  }

  const albItemsMatch = path.match(/^\/api\/photos\/albums\/(\d+)\/items$/);
  if (albItemsMatch && method === "POST") {
    const aid = Number(albItemsMatch[1]);
    const alb = st.albums.find((a) => a.id === aid);
    const ids = ((body as { item_ids?: number[] })?.item_ids || []);
    if (alb) {
      alb.item_ids = Array.from(new Set([...alb.item_ids, ...ids]));
      alb.item_count = alb.item_ids.length;
      savePhotosState(st);
      return alb;
    }
  }

  if (path === "/api/photos/duplicates") {
    return { exact_groups: [], burst_groups: [], total_reclaimable_items: 0 } as PhotoDuplicatesResponse;
  }
  if (path === "/api/photos/explore/places") {
    return {
      places: [{ location_label: "Boston, MA", city: "Boston", region: "MA", country: "US", count: 2, avg_lat: 42.35, avg_lon: -71.07, date_min: "2026-06-29", date_max: "2026-10-08", cover_photo_id: 2, cover_thumb_version: 1 }],
      regions: [{ label: "Massachusetts", count: 3 }, { label: "Illinois", count: 2 }],
      trips: [],
      geotagged_count: st.items.filter((i) => i.gps_lat != null).length,
    } as PlacesExploreResponse;
  }
  if (path === "/api/photos/explore/subjects") {
    return { scenes: [{ scene: "landscape", label: "Landscape", count: 2, cover_photo_id: 1, cover_thumb_version: 1, sample_photo_ids: [1, 3] }], tags: [{ tag: "landscape", label: "Landscape", count: 2, source: "ai", cover_photo_id: 1, cover_thumb_version: 1 }], topics: [], total_photos: st.items.length, analyzed_count: st.items.length, unanalyzed_count: 0 } as SubjectsExploreResponse;
  }
  if (path === "/api/photos/people/auto-tag" && method === "POST") {
    const p = body as { threshold?: number; dry_run?: boolean };
    return {
      dry_run: Boolean(p.dry_run),
      threshold: p.threshold ?? 0.62,
      matched_faces: 0,
      affected_clusters: 0,
      matches_by_person: [],
      batch_id: p.dry_run ? null : 1,
    };
  }
  if (path === "/api/photos/people/auto-tag/last") {
    return { last_batch: null };
  }
  if (path === "/api/photos/people/auto-tag/undo" && method === "POST") {
    return { ok: true, batch_id: 1, restored_faces: 0 };
  }
  if (path === "/api/photos/people/consolidate-names" && method === "POST") {
    return { ok: true, merged_groups: 0, merged_clusters: 0, names_merged: [] };
  }
  const faceReassignMatch = path.match(/^\/api\/photos\/faces\/(\d+)$/);
  if (faceReassignMatch && method === "PATCH") {
    return { face_id: Number(faceReassignMatch[1]), photo_id: 1, person_id: 1, faces: [] };
  }

  const similarMatch = path.match(/^\/api\/photos\/items\/(\d+)\/similar$/);
  if (similarMatch) {
    const anchorId = Number(similarMatch[1]);
    const mode = query.get("mode") || "hybrid";
    const anchor = st.items.find((x) => x.id === anchorId) ?? st.items[0];
    const results = st.items
      .filter((x) => !x.trashed && x.id !== anchor.id)
      .slice(0, 6)
      .map((item, idx) => ({
        item,
        score: Math.max(0.45, 0.91 - idx * 0.11),
        match_pct: Math.max(45, 91 - idx * 11),
        reasons: idx === 0 ? ["Visual 91%", "Same Scene"] : ["Similar Palette", "Semantic Tags"],
      }));
    return {
      anchor,
      mode,
      visual_index: {
        available: true,
        model: "resnet50_imagenet",
        indexed: st.items.length,
        total: st.items.length,
        progress: {
          running: false,
          phase: "done",
          total_candidates: st.items.length,
          processed: st.items.length,
          indexed: st.items.length,
          remaining: 0,
          photos_per_sec: 120,
        },
      },
      results,
    };
  }
  if (path === "/api/photos/similarity/status" || path === "/api/photos/similarity/index") {
    return {
      available: true,
      model: "resnet50_imagenet",
      indexed: st.items.length,
      total: st.items.length,
      progress: { running: false, phase: "done", total_candidates: st.items.length, processed: st.items.length, indexed: st.items.length, remaining: 0, photos_per_sec: 120 },
    };
  }
  if (path === "/api/photos/cull/documents/scan" && method === "POST") {
    return {
      total_scanned: st.items.filter((i) => !i.trashed).length,
      unanalyzed_photo_count: 0,
      counts_by_category: { receipt: 0, financial_statement: 0, paper_doc_screenshot: 0 },
      candidates: [],
    };
  }
  if (path === "/api/photos/cull/documents/verify-local" && method === "POST") {
    return { verified: 0, results: [], errors: [] };
  }

  if (path === "/api/photos/memories") {
    const active = st.items.filter((i) => !i.trashed);
    const favs = active.filter((i) => i.favorite);
    const memories: PhotoMemoriesResponse["memories"] = [];
    if (favs.length > 0) {
      memories.push({
        id: "favorites_reel",
        kind: "favorites",
        title: "Favorites Reel",
        subtitle: `${favs.length} starred moments`,
        badge: "FAVORITES",
        count: favs.length,
        cover_photo_id: favs[0].id,
        cover_thumb_version: favs[0].thumb_version,
        filter: { favorites_only: true },
        items: favs,
      });
    }
    const years = Array.from(new Set(active.map((i) => i.captured_date.slice(0, 4)).filter(Boolean))).sort().reverse();
    for (const yr of years.slice(0, 2)) {
      const yrItems = active.filter((i) => i.captured_date.startsWith(yr));
      if (yrItems.length > 0) {
        memories.push({
          id: `year_${yr}`,
          kind: "year_best",
          title: `Best of ${yr}`,
          subtitle: `${yrItems.length} photos curated`,
          badge: `BEST OF ${yr}`,
          count: yrItems.length,
          cover_photo_id: yrItems[0].id,
          cover_thumb_version: yrItems[0].thumb_version,
          filter: { date_from: `${yr}-01-01`, date_to: `${yr}-12-31` },
          items: yrItems,
        });
      }
    }
    const locMap = new Map<string, PhotoItem[]>();
    for (const it of active) {
      if (!it.location_label) continue;
      const arr = locMap.get(it.location_label) || [];
      arr.push(it);
      locMap.set(it.location_label, arr);
    }
    const topLoc = Array.from(locMap.entries()).sort((a, b) => b[1].length - a[1].length)[0];
    if (topLoc && topLoc[1].length > 0) {
      const shortLoc = topLoc[0].split(",")[0].trim() || topLoc[0];
      memories.push({
        id: `place_${shortLoc.toLowerCase().replace(/\s+/g, "_")}`,
        kind: "place",
        title: `Highlights in ${shortLoc}`,
        subtitle: `${topLoc[1].length} photos`,
        badge: "PLACE",
        count: topLoc[1].length,
        cover_photo_id: topLoc[1][0].id,
        cover_thumb_version: topLoc[1][0].thumb_version,
        filter: { location_label: topLoc[0] },
        items: topLoc[1],
      });
    }
    return { memories } as PhotoMemoriesResponse;
  }

  const personFacesMatch = path.match(/^\/api\/photos\/people\/(\d+)\/faces$/);
  if (personFacesMatch) {
    return {
      person_id: Number(personFacesMatch[1]),
      name: "",
      cover_face_id: null,
      total: 0,
      has_more: false,
      faces: [],
    };
  }

  if (path === "/api/photos/people") {
    return { people: [], scanned_photos: st.items.length, unscanned_photos: 0, total_faces: 0, named_people: 0, unnamed_clusters: 0, engine_available: false } as PhotoPeopleResponse;
  }
  if (path === "/api/photos/people/scan/status") return { running: false, phase: "idle", total_candidates: 0, processed: 0, scanned: 0, faces_found: 0, new_people: 0, remaining: 0, eta_sec: 0 };
  if (path === "/api/photos/import-status") return { running: false, kind: "takeout", source_label: "", phase: "idle", total_files: 0, processed: 0, imported: 0, duplicates: 0, skipped: 0, current_file: "", eta_sec: 0 };
  const tripMatch = path.match(/^\/api\/photos\/trip-matches\/(\d+)(?:\/(create-album))?$/);
  if (tripMatch) {
    const tripId = Number(tripMatch[1]);
    const isCreate = tripMatch[2] === "create-album";
    const matchedItems = st.items.filter(
      (i) => !i.trashed && i.location_label.toLowerCase().includes("boston")
    );
    if (isCreate && method === "POST") {
      const albumId = nextNumericId(st.albums, 1);
      const name = "Boston & Fenway Weekend Album";
      st.albums.push({
        id: albumId,
        name,
        description: "Matched from Wayfinder trip",
        cover_photo_id: matchedItems[0]?.id ?? 1,
        item_count: matchedItems.length,
        item_ids: matchedItems.map((m) => m.id),
        created_at: nowIso(),
        updated_at: nowIso(),
      });
      savePhotosState(st);
      return { ok: true, album_id: albumId, name, matched: matchedItems.length };
    }
    return {
      trip_id: tripId,
      trip_name: "Boston & Fenway Weekend",
      destination_city: "Boston",
      start_date: "",
      end_date: "",
      total_matches: matchedItems.length,
      items: matchedItems,
      by_day: matchedItems.length > 0 ? { "1": matchedItems } : {},
    } as TripPhotoMatchesResponse;
  }

  if (path === "/api/photos/tv/devices") {
    return { devices: [], chromecast_available: false, airplay_available: false };
  }
  if (path === "/api/photos/tv/session") return { active: false, session_id: "", device_name: "", device_type: "", source: "", total_items: 0, current_index: 0, playing: false, interval_sec: 10, tv_url: "", qr_svg: "", last_error: "", items: [] };
  if (path === "/api/photos/semantic-search") {
    return { query: query.get("q") || "", model: "siglip_base_patch16_224", visual_ready: true, indexed: 120, total: 120, results: [] };
  }
  if (/^\/api\/photos\/albums\/\d+\/shares$/.test(path)) {
    if (method === "POST") {
      return { token: "demo-share-token", album_id: 1, label: "Demo Album", expires_at: "", created_at: nowIso(), revoked: false, share_hash: "#/shared/album/demo-share-token" };
    }
    return { shares: [] };
  }
  if (path.startsWith("/api/photos/shared/")) {
    return { album: { id: 1, name: "Demo Shared Album", description: "Read-only LAN demo preview", label: "Demo", photo_count: 0, expires_at: "" }, photos: [] };
  }

  return { ok: true };
}
