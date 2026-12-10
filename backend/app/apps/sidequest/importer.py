from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Tuple
import uuid

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)
from .db import _slugify, _touch_game, compute_two_point_calibration
from .models import (
    SidequestCoordCalibration,
    SidequestImportCommitOptions,
    SidequestImportCommitResponse,
    SidequestImportCoordStats,
    SidequestImportPreviewResponse,
)

_PACK_SECTION_KEYS = ("pins", "recipes", "tech_nodes", "quests")

_SKIP_COMPONENT_TYPES = {
    "SceneComponent",
    "StaticMeshComponent",
    "SkeletalMeshComponent",
    "BoxComponent",
    "CapsuleComponent",
    "SphereComponent",
    "BillboardComponent",
    "ArrowComponent",
    "DecalComponent",
    "SplineComponent",
    "SplineMeshComponent",
    "PointLightComponent",
    "SpotLightComponent",
    "DirectionalLightComponent",
    "AudioComponent",
    "NiagaraComponent",
    "ChildActorComponent",
    "NavModifierComponent",
}

_INSTANCED_COMPONENT_TYPES = {
    "InstancedStaticMeshComponent",
    "HierarchicalInstancedStaticMeshComponent",
    "FoliageInstancedStaticMeshComponent",
}

_LOC_KEYS = (
    "RelativeLocation",
    "WorldLocation",
    "Location",
    "Position",
    "ActorLocation",
    "Translation",
)

_CANONICAL_FIELDS: Dict[str, List[str]] = {
    "pins": ["source_key", "title", "x", "y", "category", "group_name", "region", "description", "difficulty", "map_layer"],
    "recipes": [
        "source_key",
        "name",
        "category",
        "station",
        "skill_req",
        "output_qty",
        "craft_time_sec",
        "ingredients",
        "gather_sources",
        "notes",
    ],
    "tech_nodes": ["source_key", "name", "tier", "category", "prereq", "material_summary", "description"],
    "quests": [
        "source_key",
        "title",
        "quest_type",
        "act_or_group",
        "region",
        "giver",
        "prereq",
        "rewards",
        "steps",
        "notes",
    ],
}

_FIELD_CANDIDATES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "pins": {
        "source_key": ("source_key", "_row_key", "_ue_name", "id", "row_name", "key", "guid"),
        "title": (
            "title",
            "displayname",
            "display_name",
            "name",
            "label",
            "actorlabel",
            "pinname",
            "_ue_type",
            "_row_key",
            "_ue_name",
        ),
        "x": ("x", "world_x", "posx", "pos_x", "loc_x", "location_x", "coord_x", "map_x"),
        "y": ("y", "world_y", "posy", "pos_y", "loc_y", "location_y", "coord_y", "map_y"),
        "category": ("category", "type", "nodetype", "node_type", "resourcetype", "resource_type", "_ue_type", "class"),
        "group_name": ("group_name", "group", "layer", "category_group", "tag"),
        "region": ("region", "zone", "biome", "area", "_table_name"),
        "description": ("description", "desc", "tooltip", "details", "summary", "notes"),
        "difficulty": ("difficulty", "tier", "level", "threat", "danger"),
        "map_layer": ("map_layer", "sub_map", "layer_id", "floor"),
    },
    "recipes": {
        "source_key": ("source_key", "_row_key", "id", "recipe_id", "row_name"),
        "name": ("name", "displayname", "display_name", "itemname", "item_name", "resultitem", "outputitem", "title", "_row_key"),
        "category": ("category", "itemtype", "item_category", "group", "type"),
        "station": ("station", "workbench", "craftingstation", "crafting_station", "bench", "facility"),
        "skill_req": ("skill_req", "skill", "requiredskill", "profession", "tech", "unlock"),
        "output_qty": ("output_qty", "outputcount", "output_count", "resultcount", "yield", "quantity", "amount"),
        "craft_time_sec": ("craft_time_sec", "crafttime", "craft_time", "duration", "time"),
        "ingredients": ("ingredients", "requireditems", "required_items", "recipeingredients", "inputs", "materials", "cost"),
        "gather_sources": ("gather_sources", "sources", "dropsfrom", "drop_sources"),
        "notes": ("notes", "description", "desc", "tooltip"),
    },
    "tech_nodes": {
        "source_key": ("source_key", "_row_key", "id", "tech_id", "row_name"),
        "name": ("name", "displayname", "display_name", "title", "techname", "unlockname", "_row_key"),
        "tier": ("tier", "age", "era", "level", "tech_tier", "stage"),
        "category": ("category", "branch", "group", "type", "department"),
        "prereq": ("prereq", "prerequisite", "prerequisites", "requiredtech", "parent", "requires"),
        "material_summary": ("material_summary", "materials", "cost", "researchcost", "unlockcost", "requirements"),
        "description": ("description", "desc", "summary", "tooltip", "notes"),
    },
    "quests": {
        "source_key": ("source_key", "_row_key", "id", "quest_id", "row_name"),
        "title": ("title", "displayname", "display_name", "questname", "quest_name", "name", "_row_key"),
        "quest_type": ("quest_type", "type", "category", "is_main", "kind"),
        "act_or_group": ("act_or_group", "act", "chapter", "group", "faction", "arc"),
        "region": ("region", "zone", "location", "area", "biome"),
        "giver": ("giver", "questgiver", "npc", "character", "start_npc"),
        "prereq": ("prereq", "prerequisite", "prerequisites", "requiredquest", "requires"),
        "rewards": ("rewards", "reward", "xp", "renown", "items"),
        "steps": ("steps", "objectives", "tasks", "stages", "goals"),
        "notes": ("notes", "description", "desc", "summary", "journal"),
    },
}


def _decode_bytes(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _clean_ue_name(raw: str) -> str:
    s = str(raw or "").strip().strip("'\"")
    if not s:
        return ""
    # Handle "BlueprintGeneratedClass'/Game/.../BP_CopperVein.BP_CopperVein_C'" or "/Game/.../Foo.Foo"
    if "'" in s and s.endswith("'"):
        s = s.split("'", 1)[1].rstrip("'")
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    if ":" in s:
        s = s.split(":", 1)[-1]
    if "." in s:
        parts = s.split(".")
        s = parts[-1] if parts[-1] else parts[0]
    if s.endswith("_C"):
        s = s[:-2]
    return s.strip()


def _clean_ue_type(raw: str) -> str:
    s = _clean_ue_name(raw)
    if s.startswith("BP_"):
        s = s[3:]
    elif s.startswith("SM_"):
        s = s[3:]
    # Remove trailing instance ids like CopperVein_12 -> CopperVein
    s = re.sub(r"_\d+$", "", s)
    # Add spacing for CamelCase if readable
    readable = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).replace("_", " ").strip()
    return readable or s


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _is_xy_dict(val: Any) -> bool:
    if not isinstance(val, dict):
        return False
    has_x = "X" in val or "x" in val
    has_y = "Y" in val or "y" in val
    if not (has_x and has_y):
        return False
    xv = _to_float(val.get("X", val.get("x")))
    yv = _to_float(val.get("Y", val.get("y")))
    return xv is not None and yv is not None


def _extract_xyz(val: Any) -> Optional[Tuple[float, float, Optional[float]]]:
    if not isinstance(val, dict):
        return None
    if _is_xy_dict(val):
        x = _to_float(val.get("X", val.get("x")))
        y = _to_float(val.get("Y", val.get("y")))
        z = _to_float(val.get("Z", val.get("z")))
        if x is not None and y is not None:
            return (x, y, z)
    if "Translation" in val and _is_xy_dict(val["Translation"]):
        return _extract_xyz(val["Translation"])
    if "Transform" in val:
        return _extract_xyz(val["Transform"])
    return None


def _unwrap_ue_value(val: Any) -> Any:
    if isinstance(val, dict):
        for tk in ("LocalizedString", "SourceString", "CultureInvariantString"):
            if tk in val and val[tk] is not None:
                return str(val[tk]).strip()
        if "RowName" in val and val["RowName"] is not None:
            return str(val["RowName"]).strip()
        if "AssetPathName" in val and val["AssetPathName"] is not None:
            return _clean_ue_name(str(val["AssetPathName"]))
        if "ObjectName" in val and val["ObjectName"] is not None:
            return _clean_ue_name(str(val["ObjectName"]))
        if _is_xy_dict(val):
            out = {
                "X": float(val.get("X", val.get("x"))),
                "Y": float(val.get("Y", val.get("y"))),
            }
            zv = _to_float(val.get("Z", val.get("z")))
            if zv is not None:
                out["Z"] = zv
            return out
        return {str(k): _unwrap_ue_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_unwrap_ue_value(item) for item in val]
    return val


def _extract_loc_from_props(props: Dict[str, Any]) -> Optional[Tuple[float, float, Optional[float]]]:
    for lk in _LOC_KEYS:
        if lk in props:
            coords = _extract_xyz(props[lk])
            if coords is not None:
                return coords
    # Direct scalar X/Y
    if ("X" in props or "x" in props) and ("Y" in props or "y" in props):
        xv = _to_float(props.get("X", props.get("x")))
        yv = _to_float(props.get("Y", props.get("y")))
        zv = _to_float(props.get("Z", props.get("z")))
        if xv is not None and yv is not None:
            return (xv, yv, zv)
    return None


def _flatten_props(props: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, raw_v in props.items():
        key = f"{prefix}{k}" if prefix else str(k)
        v = _unwrap_ue_value(raw_v)
        if _is_xy_dict(v):
            x = float(v["X"])
            y = float(v["Y"])
            out[f"{key}.X"] = x
            out[f"{key}.Y"] = y
            if "x" not in out:
                out["x"] = x
            if "y" not in out:
                out["y"] = y
            if "Z" in v:
                out[f"{key}.Z"] = float(v["Z"])
                if "z" not in out:
                    out["z"] = float(v["Z"])
        elif isinstance(v, dict):
            # One level deeper for Translation / nested structs without exploding lists
            if "Translation" in v and _is_xy_dict(v["Translation"]):
                t = v["Translation"]
                out[f"{key}.X"] = float(t["X"])
                out[f"{key}.Y"] = float(t["Y"])
                if "x" not in out:
                    out["x"] = float(t["X"])
                if "y" not in out:
                    out["y"] = float(t["Y"])
            else:
                out[key] = v
                for sk, sv in v.items():
                    if not isinstance(sv, (dict, list)):
                        out[f"{key}.{sk}"] = sv
        else:
            out[key] = v
    return out


def _parse_ue_datatables(objs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for obj in objs:
        rows = obj.get("Rows")
        if not isinstance(rows, dict):
            continue
        table_name = _clean_ue_name(str(obj.get("Name") or ""))
        for row_key, row_val in rows.items():
            if not isinstance(row_val, dict):
                continue
            flat = _flatten_props(row_val)
            flat["_row_key"] = str(row_key)
            if table_name:
                flat["_table_name"] = table_name
            records.append(flat)
    return records


def _parse_ue_actors(objs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Pass 1: gather component locations keyed by Outer actor name AND full component name
    outer_loc_map: Dict[str, Tuple[float, float, Optional[float]]] = {}
    comp_loc_map: Dict[str, Tuple[float, float, Optional[float]]] = {}
    for obj in objs:
        if not isinstance(obj, dict):
            continue
        props = obj.get("Properties")
        if not isinstance(props, dict):
            continue
        coords = _extract_loc_from_props(props)
        if coords is None:
            continue
        outer = str(obj.get("Outer") or "").strip()
        cname = str(obj.get("Name") or "").strip()
        if outer and outer not in outer_loc_map:
            outer_loc_map[outer] = coords
        if cname:
            comp_loc_map[cname] = coords

    records: List[Dict[str, Any]] = []
    for idx, obj in enumerate(objs):
        if not isinstance(obj, dict):
            continue
        ue_type_raw = str(obj.get("Type") or "")
        ue_name_raw = str(obj.get("Name") or f"Actor_{idx}")
        props = obj.get("Properties") if isinstance(obj.get("Properties"), dict) else {}

        # Instanced foliage / ore clusters (PerInstanceSMData)
        if ue_type_raw in _INSTANCED_COMPONENT_TYPES and isinstance(props.get("PerInstanceSMData"), list):
            mesh_label = _clean_ue_type(str(props.get("StaticMesh", {}).get("ObjectName") or props.get("StaticMesh") or ue_type_raw))
            outer = str(obj.get("Outer") or "")
            for inst_idx, inst in enumerate(props["PerInstanceSMData"]):
                if not isinstance(inst, dict):
                    continue
                coords = _extract_xyz(inst.get("Transform") or inst)
                if coords is None:
                    continue
                records.append(
                    {
                        "_ue_name": f"{ue_name_raw}_{inst_idx}",
                        "_ue_type": mesh_label or _clean_ue_type(ue_type_raw),
                        "title": mesh_label or _clean_ue_type(ue_type_raw),
                        "x": coords[0],
                        "y": coords[1],
                        **({"z": coords[2]} if coords[2] is not None else {}),
                        **({"_outer": outer} if outer else {}),
                    }
                )
            continue

        if ue_type_raw in _SKIP_COMPONENT_TYPES or ue_type_raw in _INSTANCED_COMPONENT_TYPES:
            continue

        # Also check RootComponent link in properties
        coords = _extract_loc_from_props(props)
        if coords is None and isinstance(props.get("RootComponent"), dict):
            rc_obj = str(props["RootComponent"].get("ObjectName") or "")
            # e.g. "SceneComponent'DefaultSceneRoot'" or "SceneComponent'PersistentLevel.BP_Copper_1.SceneComp'"
            rc_clean = _clean_ue_name(rc_obj)
            coords = comp_loc_map.get(rc_clean) or outer_loc_map.get(ue_name_raw)
        if coords is None:
            coords = outer_loc_map.get(ue_name_raw)

        flat = _flatten_props(props)
        flat["_ue_name"] = ue_name_raw
        flat["_ue_type"] = _clean_ue_type(ue_type_raw) or ue_name_raw
        if coords is not None:
            flat.setdefault("x", coords[0])
            flat.setdefault("y", coords[1])
            if coords[2] is not None:
                flat.setdefault("z", coords[2])

        # Only include records that carry properties or stitched coordinates
        if coords is not None or props:
            records.append(flat)

    return records


def parse_uploaded_records(
    raw_bytes: bytes,
    filename: str = "",
) -> Tuple[str, List[Dict[str, Any]], Optional[Dict[str, Any]], List[str]]:
    """Parse FModel UE5 JSON, Sidequest Pack JSON, generic JSON, or CSV/TSV into flat records."""
    warnings: List[str] = []
    text = _decode_bytes(raw_bytes).strip()
    if not text:
        raise ValueError("Uploaded file is empty.")

    lower_name = (filename or "").lower()
    is_json_text = text.startswith("{") or text.startswith("[")
    if not is_json_text and lower_name.endswith(".json"):
        raise ValueError("File has .json extension but does not contain valid JSON.")

    if is_json_text:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON syntax: {exc}") from exc

        # 1. Full Sidequest Pack JSON
        if isinstance(data, dict) and any(isinstance(data.get(k), list) for k in _PACK_SECTION_KEYS):
            return "sidequest_pack", [], data, warnings

        # 2. FModel UDataTable JSON (dict with Rows, or list with Rows)
        if isinstance(data, dict) and isinstance(data.get("Rows"), dict):
            recs = _parse_ue_datatables([data])
            if not recs:
                raise ValueError("DataTable 'Rows' object contained no importable records.")
            return "ue_datatable", recs, None, warnings

        if isinstance(data, list) and data and all(isinstance(it, dict) for it in data):
            if any(isinstance(it.get("Rows"), dict) for it in data):
                recs = _parse_ue_datatables(data)
                if not recs:
                    raise ValueError("DataTable 'Rows' list contained no importable records.")
                return "ue_datatable", recs, None, warnings

            # 3. FModel Level / Actor export list
            if any("Type" in it and ("Properties" in it or "Name" in it) for it in data[:12]):
                recs = _parse_ue_actors(data)
                if not recs:
                    raise ValueError("No actors or coordinate components were found in the UE export JSON.")
                return "ue_actors", recs, None, warnings

            # 4. Generic array of objects
            recs = [_flatten_props(it) for it in data]
            return "json_array", recs, None, warnings

        # 5. Dict of row dicts ({"CopperIngot": {...}, ...})
        if isinstance(data, dict):
            for wrapper_key in ("items", "data", "records", "rows", "markers", "nodes"):
                if isinstance(data.get(wrapper_key), list):
                    arr = [it for it in data[wrapper_key] if isinstance(it, dict)]
                    return "json_array", [_flatten_props(it) for it in arr], None, warnings
            dict_rows: List[Dict[str, Any]] = []
            for k, v in data.items():
                if isinstance(v, dict):
                    flat = _flatten_props(v)
                    flat.setdefault("_row_key", str(k))
                    dict_rows.append(flat)
            if dict_rows:
                return "json_dict", dict_rows, None, warnings

        raise ValueError("Unsupported JSON shape. Expected an array of objects, UDataTable Rows, or UE Actor list.")

    # CSV / TSV parsing
    delimiter = "\t" if lower_name.endswith(".tsv") or ("\t" in text.splitlines()[0] and "," not in text.splitlines()[0]) else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("CSV/TSV file has no header row.")
    records = []
    for row in reader:
        cleaned = {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
        if any(str(v or "").strip() for v in cleaned.values()):
            records.append(cleaned)
    if not records:
        raise ValueError("CSV/TSV file contained no data rows.")
    return "csv", records, None, warnings


def _pick_field(available_fields: List[str], candidates: Tuple[str, ...]) -> str:
    lower_map = {f.lower(): f for f in available_fields}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    # Substring fallback for CamelCase UE fields like "ResourceDisplayName"
    for cand in candidates:
        if len(cand) < 4:
            continue
        for fl, orig in lower_map.items():
            if cand in fl:
                return orig
    return ""


def _collect_available_fields(records: List[Dict[str, Any]]) -> List[str]:
    seen: List[str] = []
    seen_set = set()
    for row in records[:60]:
        for k in row.keys():
            if k not in seen_set:
                seen_set.add(k)
                seen.append(k)
            if len(seen) >= 80:
                return seen
    return seen


def infer_target_and_mapping(
    records: List[Dict[str, Any]],
    requested_kind: str = "auto",
) -> Tuple[str, List[str], Dict[str, str]]:
    available = _collect_available_fields(records)
    low_set = {f.lower() for f in available}

    target_kind = (requested_kind or "auto").strip().lower()
    if target_kind == "auto" or target_kind not in _CANONICAL_FIELDS:
        has_xy = any(k in low_set for k in ("x", "world_x", "posx", "pos_x", "relativelocation.x", "location.x")) and any(
            k in low_set for k in ("y", "world_y", "posy", "pos_y", "relativelocation.y", "location.y")
        )
        has_recipe = any(
            any(tok in f for tok in ("ingredient", "requireditem", "crafttime", "station", "workbench"))
            for f in low_set
        )
        has_quest = any(
            any(tok in f for tok in ("quest", "giver", "objective", "steps", "reward"))
            for f in low_set
        )
        has_tech = any(
            any(tok in f for tok in ("tech", "research", "prereq", "unlock"))
            for f in low_set
        )
        if has_recipe:
            target_kind = "recipes"
        elif has_quest and not has_xy:
            target_kind = "quests"
        elif has_tech and not has_xy:
            target_kind = "tech_nodes"
        elif has_xy:
            target_kind = "pins"
        else:
            target_kind = "pins"

    candidates = _FIELD_CANDIDATES[target_kind]
    mapping: Dict[str, str] = {}
    for canonical, cands in candidates.items():
        picked = _pick_field(available, cands)
        if picked:
            mapping[canonical] = picked
    return target_kind, available, mapping


def compute_coord_stats(
    records: List[Dict[str, Any]],
    x_field: str,
    y_field: str,
    swap_xy: bool = False,
) -> SidequestImportCoordStats:
    if not x_field or not y_field:
        return SidequestImportCoordStats()
    xs: List[float] = []
    ys: List[float] = []
    for row in records:
        xv = _to_float(row.get(x_field))
        yv = _to_float(row.get(y_field))
        if xv is None or yv is None:
            continue
        if swap_xy:
            xv, yv = yv, xv
        xs.append(xv)
        ys.append(yv)
    if not xs:
        return SidequestImportCoordStats()
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    looks_world = min_x < 0.0 or max_x > 1000.0 or min_y < 0.0 or max_y > 1000.0
    return SidequestImportCoordStats(
        count_with_coords=len(xs),
        min_x=round(min_x, 3),
        max_x=round(max_x, 3),
        min_y=round(min_y, 3),
        max_y=round(max_y, 3),
        looks_like_world_coords=looks_world,
    )


def _auto_fit_transform(
    rx: float,
    ry: float,
    stats: SidequestImportCoordStats,
    flip_y: bool = False,
) -> Tuple[float, float]:
    min_x = stats.min_x if stats.min_x is not None else 0.0
    max_x = stats.max_x if stats.max_x is not None else 1000.0
    min_y = stats.min_y if stats.min_y is not None else 0.0
    max_y = stats.max_y if stats.max_y is not None else 1000.0
    span_x = max(1e-6, max_x - min_x)
    span_y = max(1e-6, max_y - min_y)
    max_span = max(span_x, span_y)
    scale = 940.0 / max_span
    pad_x = 30.0 + (940.0 - span_x * scale) * 0.5
    pad_y = 30.0 + (940.0 - span_y * scale) * 0.5
    mx = pad_x + (rx - min_x) * scale
    ny_norm = (max_y - ry) if flip_y else (ry - min_y)
    my = pad_y + ny_norm * scale
    return (max(0.0, min(1000.0, round(mx, 2))), max(0.0, min(1000.0, round(my, 2))))


def transform_world_to_map(
    raw_x: float,
    raw_y: float,
    coord_mode: str,
    calibration: Optional[SidequestCoordCalibration],
    stats: SidequestImportCoordStats,
    swap_xy: bool = False,
    flip_y: bool = False,
) -> Tuple[float, float]:
    rx, ry = (raw_y, raw_x) if swap_xy else (raw_x, raw_y)

    eff_mode = (coord_mode or "saved").strip().lower()
    if eff_mode == "saved":
        if calibration and calibration.enabled and calibration.mode == "two_point":
            cal = compute_two_point_calibration(calibration)
            cx, cy = (raw_y, raw_x) if (swap_xy or cal.swap_xy) else (raw_x, raw_y)
            mx = cal.scale_x * cx + cal.offset_x
            my = cal.scale_y * cy + cal.offset_y
            if cal.flip_y or flip_y:
                my = 1000.0 - my
            if cal.clamp_to_bounds:
                mx = max(0.0, min(1000.0, mx))
                my = max(0.0, min(1000.0, my))
            return (round(mx, 2), round(my, 2))
        eff_mode = "auto_fit" if stats.looks_like_world_coords else "direct"

    if eff_mode == "auto_fit":
        return _auto_fit_transform(rx, ry, stats, flip_y=flip_y)

    # direct 0..1000
    my = (1000.0 - ry) if flip_y else ry
    return (max(0.0, min(1000.0, round(rx, 2))), max(0.0, min(1000.0, round(my, 2))))


def _row_passes_filter(row: Dict[str, Any], filter_field: str, filter_contains: str) -> bool:
    terms_raw = (filter_contains or "").strip()
    if not terms_raw:
        return True
    terms = [t.strip().lower() for t in terms_raw.split(",") if t.strip()]
    if not terms:
        return True
    if filter_field and filter_field in row:
        haystack = str(row.get(filter_field) or "").lower()
    else:
        haystack = " ".join(str(v or "") for v in row.values()).lower()
    return any(t in haystack for t in terms)


def _infer_pin_group(category: str, existing_group: str, default_group: str) -> str:
    if existing_group:
        return existing_group
    low = (category or "").lower()
    if any(k in low for k in ("ore", "copper", "tin", "iron", "granite", "peat", "coal", "salt", "mine")):
        return "Ore & Mining"
    if any(k in low for k in ("reed", "flax", "hemp", "garlic", "sage", "berry", "herb", "mushroom", "wheat")):
        return "Farming & Herbs"
    if any(k in low for k in ("bandit", "brigand", "raider", "camp", "enemy", "boss")):
        return "Bandit Camps"
    if any(k in low for k in ("trader", "merchant", "elder", "villager", "npc")):
        return "Traders & Villagers"
    if any(k in low for k in ("wolf", "boar", "deer", "bear", "wildlife")):
        return "Wildlife"
    if any(k in low for k in ("village", "town", "shrine", "fast travel", "poi")):
        return "Settlements & POIs"
    return default_group or "Settlements & POIs"


def _parse_ingredients(val: Any) -> List[Dict[str, Any]]:
    if val is None or val == "":
        return []
    out: List[Dict[str, Any]] = []
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("[") or s.startswith("{"):
            try:
                return _parse_ingredients(json.loads(s))
            except Exception:
                pass
        for part in re.split(r"[;,|]+", s):
            p = part.strip()
            if not p:
                continue
            m1 = re.match(r"^(\d+(?:\.\d+)?)\s*[xX×]?\s+(.+)$", p)
            m2 = re.match(r"^(.+?)\s*[xX×:]\s*(\d+(?:\.\d+)?)$", p)
            if m2:
                out.append({"item_name": m2.group(1).strip(), "qty": float(m2.group(2))})
            elif m1:
                out.append({"item_name": m1.group(2).strip(), "qty": float(m1.group(1))})
            else:
                out.append({"item_name": p, "qty": 1.0})
        return out
    if isinstance(val, dict):
        for k, v in val.items():
            qty = _to_float(v)
            if str(k).strip() and qty is not None and qty > 0:
                out.append({"item_name": str(k).strip(), "qty": qty})
        return out
    if isinstance(val, list):
        for item in val:
            if isinstance(item, str) and item.strip():
                out.extend(_parse_ingredients(item))
            elif isinstance(item, dict):
                name = (
                    item.get("item_name")
                    or item.get("ItemId")
                    or item.get("ItemID")
                    or item.get("ItemName")
                    or item.get("Item")
                    or item.get("Name")
                    or item.get("RowName")
                    or item.get("Resource")
                    or ""
                )
                name_clean = _clean_ue_name(str(name))
                qty = _to_float(
                    item.get("qty")
                    if item.get("qty") is not None
                    else item.get("Count")
                    if item.get("Count") is not None
                    else item.get("Amount")
                    if item.get("Amount") is not None
                    else item.get("Quantity")
                    if item.get("Quantity") is not None
                    else 1.0
                )
                if name_clean and qty is not None and qty > 0:
                    out.append({"item_name": name_clean, "qty": qty})
    return out


def _parse_str_list(val: Any) -> List[str]:
    if val is None or val == "":
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        return [p.strip() for p in re.split(r"[;|,]+", s) if p.strip()]
    return [str(val).strip()]


def _parse_quest_steps(val: Any) -> List[Dict[str, Any]]:
    if val is None or val == "":
        return []
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                return _parse_quest_steps(json.loads(s))
            except Exception:
                pass
        return [{"text": p.strip(), "done": False} for p in re.split(r"[;|\n]+", s) if p.strip()]
    if isinstance(val, list):
        steps: List[Dict[str, Any]] = []
        for item in val:
            if isinstance(item, str) and item.strip():
                steps.append({"text": item.strip(), "done": False})
            elif isinstance(item, dict):
                txt = str(
                    item.get("text")
                    or item.get("Description")
                    or item.get("Objective")
                    or item.get("Title")
                    or item.get("Name")
                    or ""
                ).strip()
                if txt:
                    steps.append({"text": txt, "done": bool(item.get("done"))})
        return steps
    return []


def _sanitize_sample(row: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in list(row.items())[:14]:
        if isinstance(v, (dict, list)):
            out[k] = json.dumps(v)[:140]
        elif isinstance(v, str) and len(v) > 140:
            out[k] = v[:137] + "..."
        else:
            out[k] = v
    return out


def preview_import_file(
    raw_bytes: bytes,
    filename: str,
    target_kind: str = "auto",
    calibration: Optional[SidequestCoordCalibration] = None,
) -> SidequestImportPreviewResponse:
    detected_format, records, pack_data, warnings = parse_uploaded_records(raw_bytes, filename)
    if detected_format == "sidequest_pack" and pack_data is not None:
        sections = {k: len(pack_data[k]) for k in _PACK_SECTION_KEYS if isinstance(pack_data.get(k), list)}
        total = sum(sections.values())
        sample_pins = (pack_data.get("pins") or [])[:8]
        return SidequestImportPreviewResponse(
            filename=filename,
            detected_format="sidequest_pack",
            detected_kind="pack",
            total_rows=total,
            available_fields=list(sections.keys()),
            suggested_mapping={},
            coord_stats=SidequestImportCoordStats(count_with_coords=len(pack_data.get("pins") or [])),
            sample_raw=[_sanitize_sample(r) for r in sample_pins if isinstance(r, dict)],
            sample_mapped=[_sanitize_sample(r) for r in sample_pins if isinstance(r, dict)],
            pack_sections=sections,
            warnings=warnings,
        )

    eff_kind, available_fields, mapping = infer_target_and_mapping(records, target_kind)
    x_field = mapping.get("x", "")
    y_field = mapping.get("y", "")
    coord_stats = compute_coord_stats(records, x_field, y_field)

    if eff_kind == "pins" and coord_stats.count_with_coords == 0:
        warnings.append("No numeric X/Y coordinates detected yet. Select X/Y fields or switch Target Kind.")
    elif eff_kind == "pins" and coord_stats.looks_like_world_coords:
        if calibration and calibration.enabled:
            warnings.append("World coordinates detected — Saved 2-Point Calibration will convert them to 0..1000 map space.")
        else:
            warnings.append("World coordinates outside 0..1000 detected — use 2-Point Calibration or Auto-Fit to Bounds.")

    sample_mapped: List[Dict[str, Any]] = []
    for row in records[:8]:
        mapped_row: Dict[str, Any] = {}
        for canon in _CANONICAL_FIELDS[eff_kind]:
            src = mapping.get(canon, "")
            if src and src in row:
                mapped_row[canon] = row.get(src)
        if eff_kind == "pins":
            rx = _to_float(mapped_row.get("x"))
            ry = _to_float(mapped_row.get("y"))
            if rx is not None and ry is not None:
                mx, my = transform_world_to_map(rx, ry, "saved", calibration, coord_stats)
                mapped_row["map_x"] = mx
                mapped_row["map_y"] = my
        sample_mapped.append(_sanitize_sample(mapped_row))

    return SidequestImportPreviewResponse(
        filename=filename,
        detected_format=detected_format,
        detected_kind=eff_kind,
        total_rows=len(records),
        available_fields=available_fields,
        suggested_mapping=mapping,
        coord_stats=coord_stats,
        sample_raw=[_sanitize_sample(r) for r in records[:8]],
        sample_mapped=sample_mapped,
        warnings=warnings,
    )


def ai_suggest_import_mapping(
    core_conn: sqlite3.Connection,
    target_kind: str,
    available_fields: List[str],
    sample_rows: List[Dict[str, Any]],
    local_only: bool = False,
) -> Tuple[Dict[str, str], str]:
    kind = target_kind if target_kind in _CANONICAL_FIELDS else "pins"
    canonical = _CANONICAL_FIELDS[kind]
    prompt = (
        f"Map game export columns/fields to Sidequest's '{kind}' schema.\n"
        f"Target canonical fields: {json.dumps(canonical)}\n"
        f"Available source fields: {json.dumps(available_fields[:60])}\n"
        f"Sample rows: {json.dumps(sample_rows[:2])}\n\n"
        "Return a valid JSON object mapping canonical target field names to exact source field names "
        "from Available source fields. Omit canonical fields that have no good match."
    )
    if local_only:
        parsed, actual_model = call_local_loaded_json(core_conn, prompt, temperature=0.1, timeout=90)
    else:
        api_key = require_gemini_key(core_conn, app_id="sidequest")
        parsed = call_gemini_json(api_key, prompt, temperature=0.1, timeout=90)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    valid_src = set(available_fields)
    valid_dst = set(canonical)
    cleaned: Dict[str, str] = {}
    if isinstance(parsed, dict):
        for dst, src in parsed.items():
            if dst in valid_dst and isinstance(src, str) and src in valid_src:
                cleaned[dst] = src
    return cleaned, actual_model


def _upsert_pins(
    conn: sqlite3.Connection,
    game_id: str,
    records: List[Dict[str, Any]],
    mapping: Dict[str, str],
    options: SidequestImportCommitOptions,
    calibration: Optional[SidequestCoordCalibration],
) -> Tuple[int, int, int, int, List[str]]:
    warnings: List[str] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    x_field = mapping.get("x", "")
    y_field = mapping.get("y", "")
    stats = compute_coord_stats(records, x_field, y_field, swap_xy=options.swap_xy)

    existing_by_source: Dict[str, sqlite3.Row] = {}
    existing_by_name_cat: Dict[Tuple[str, str], sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM sq_pins WHERE game_id = ?", (game_id,)).fetchall():
        sk = str(row["source_key"] or "").strip()
        if sk:
            existing_by_source[sk] = row
        existing_by_name_cat[(str(row["title"]).strip().lower(), str(row["category"]).strip().lower())] = row

    inserted = updated = skipped = 0
    touched_ids: set[str] = set()

    for idx, rec in enumerate(records):
        if not _row_passes_filter(rec, options.filter_field, options.filter_contains):
            skipped += 1
            continue
        rx = _to_float(rec.get(x_field)) if x_field else _to_float(rec.get("x"))
        ry = _to_float(rec.get(y_field)) if y_field else _to_float(rec.get("y"))
        if rx is None or ry is None:
            skipped += 1
            continue

        mx, my = transform_world_to_map(
            rx,
            ry,
            coord_mode=options.coord_mode,
            calibration=calibration,
            stats=stats,
            swap_xy=options.swap_xy,
            flip_y=options.flip_y,
        )

        cat = str(rec.get(mapping.get("category", "")) or rec.get("category") or rec.get("_ue_type") or options.default_category).strip()[:80]
        if not cat:
            cat = options.default_category or "Point of Interest"
        title = str(
            rec.get(mapping.get("title", ""))
            or rec.get("title")
            or rec.get("_ue_type")
            or rec.get("_row_key")
            or cat
        ).strip()[:120]
        group_name = _infer_pin_group(
            cat,
            str(rec.get(mapping.get("group_name", "")) or rec.get("group_name") or "").strip(),
            options.default_group,
        )[:80]
        region = str(rec.get(mapping.get("region", "")) or rec.get("region") or options.default_region).strip()[:80]
        desc = str(rec.get(mapping.get("description", "")) or rec.get("description") or "").strip()[:500]
        diff = str(rec.get(mapping.get("difficulty", "")) or rec.get("difficulty") or "").strip()[:40]
        map_layer = str(rec.get(mapping.get("map_layer", "")) or rec.get("map_layer") or "main").strip()[:40] or "main"
        icon_url = str(rec.get("icon_url") or "").strip()[:240]

        raw_sk = str(rec.get(mapping.get("source_key", "")) or rec.get("source_key") or rec.get("_row_key") or rec.get("_ue_name") or "").strip()
        source_key = raw_sk[:140] if raw_sk else f"{_slugify(cat)}:{round(rx, 1)}:{round(ry, 1)}:{idx}"

        match = existing_by_source.get(source_key)
        if match is None and not raw_sk:
            match = existing_by_name_cat.get((title.lower(), cat.lower()))
        elif match is None and raw_sk:
            # Also match legacy/hand-seeded identical title+cat if no source_key was set on it yet
            cand = existing_by_name_cat.get((title.lower(), cat.lower()))
            if cand is not None and not str(cand["source_key"] or "").strip():
                match = cand

        if match is not None:
            pid = str(match["id"])
            conn.execute(
                """
                UPDATE sq_pins
                SET title = ?, group_name = ?, category = ?, region = ?,
                    x = ?, y = ?, description = ?, difficulty = ?, source_key = ?, map_layer = ?, icon_url = ?
                WHERE id = ?
                """,
                (title, group_name, cat, region, mx, my, desc, diff, source_key, map_layer, icon_url, pid),
            )
            touched_ids.add(pid)
            updated += 1
        else:
            pid = f"{game_id}-imp-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO sq_pins (
                    id, game_id, title, group_name, category, region, x, y,
                    description, difficulty, notes, found, is_custom, color, source_key, map_layer, icon_url, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, 0, '', ?, ?, ?, ?)
                """,
                (pid, game_id, title, group_name, cat, region, mx, my, desc, diff, source_key, map_layer, icon_url, now_iso),
            )
            touched_ids.add(pid)
            inserted += 1

    deleted = 0
    if options.replace_unmatched_imported and touched_ids:
        rows = conn.execute(
            "SELECT id FROM sq_pins WHERE game_id = ? AND is_custom = 0 AND found = 0",
            (game_id,),
        ).fetchall()
        to_del = [str(r["id"]) for r in rows if str(r["id"]) not in touched_ids]
        for pid in to_del:
            conn.execute("DELETE FROM sq_pins WHERE id = ?", (pid,))
            deleted += 1

    if inserted > 0 or updated > 0:
        reg_rows = conn.execute(
            "SELECT DISTINCT region FROM sq_pins WHERE game_id = ? AND TRIM(region) != '' ORDER BY region LIMIT 30",
            (game_id,),
        ).fetchall()
        synced_regions = [str(r["region"]).strip() for r in reg_rows if str(r["region"]).strip()]
        if synced_regions:
            conn.execute(
                "UPDATE sq_games SET regions_json = ? WHERE id = ?",
                (json.dumps(synced_regions), game_id),
            )

    return inserted, updated, skipped, deleted, warnings


def _upsert_recipes(
    conn: sqlite3.Connection,
    game_id: str,
    records: List[Dict[str, Any]],
    mapping: Dict[str, str],
    options: SidequestImportCommitOptions,
) -> Tuple[int, int, int, List[str]]:
    warnings: List[str] = []
    existing_by_source: Dict[str, sqlite3.Row] = {}
    existing_by_name: Dict[str, sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM sq_recipes WHERE game_id = ?", (game_id,)).fetchall():
        sk = str(row["source_key"] or "").strip()
        if sk:
            existing_by_source[sk] = row
        existing_by_name[str(row["name"]).strip().lower()] = row

    inserted = updated = skipped = 0
    for rec in records:
        if not _row_passes_filter(rec, options.filter_field, options.filter_contains):
            skipped += 1
            continue
        name = str(
            rec.get(mapping.get("name", ""))
            or rec.get("name")
            or rec.get("_row_key")
            or ""
        ).strip()[:120]
        if not name:
            skipped += 1
            continue
        category = str(rec.get(mapping.get("category", "")) or rec.get("category") or "Materials").strip()[:80]
        station = str(rec.get(mapping.get("station", "")) or rec.get("station") or "Workbench").strip()[:80]
        skill_req = str(rec.get(mapping.get("skill_req", "")) or rec.get("skill_req") or "").strip()[:80]
        out_qty = _to_float(rec.get(mapping.get("output_qty", "")) or rec.get("output_qty")) or 1.0
        craft_sec = int(_to_float(rec.get(mapping.get("craft_time_sec", "")) or rec.get("craft_time_sec")) or 10)
        ings = _parse_ingredients(rec.get(mapping.get("ingredients", "")) if mapping.get("ingredients") else rec.get("ingredients"))
        sources = _parse_str_list(rec.get(mapping.get("gather_sources", "")) if mapping.get("gather_sources") else rec.get("gather_sources"))
        notes = str(rec.get(mapping.get("notes", "")) or rec.get("notes") or "").strip()[:400]
        icon_url = str(rec.get("icon_url") or "").strip()[:240]
        stats_raw = rec.get("stats") if isinstance(rec.get("stats"), dict) else {}
        stats_json = json.dumps(stats_raw)

        raw_sk = str(rec.get(mapping.get("source_key", "")) or rec.get("source_key") or rec.get("_row_key") or _slugify(name)).strip()[:140]
        match = existing_by_source.get(raw_sk) or existing_by_name.get(name.lower())

        if match is not None:
            conn.execute(
                """
                UPDATE sq_recipes
                SET name = ?, category = ?, station = ?, skill_req = ?,
                    output_qty = ?, craft_time_sec = ?, ingredients_json = ?,
                    gather_sources_json = ?, notes = ?, source_key = ?, icon_url = ?, stats_json = ?
                WHERE id = ?
                """,
                (
                    name,
                    category,
                    station,
                    skill_req,
                    max(0.1, float(out_qty)),
                    max(0, craft_sec),
                    json.dumps(ings),
                    json.dumps(sources),
                    notes,
                    raw_sk,
                    icon_url,
                    stats_json,
                    match["id"],
                ),
            )
            updated += 1
        else:
            rid = f"{game_id}-rec-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO sq_recipes (
                    id, game_id, name, category, station, skill_req,
                    output_qty, craft_time_sec, ingredients_json, gather_sources_json, notes, source_key, icon_url, stats_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    game_id,
                    name,
                    category,
                    station,
                    skill_req,
                    max(0.1, float(out_qty)),
                    max(0, craft_sec),
                    json.dumps(ings),
                    json.dumps(sources),
                    notes,
                    raw_sk,
                    icon_url,
                    stats_json,
                ),
            )
            inserted += 1

    return inserted, updated, skipped, warnings


def _upsert_tech_nodes(
    conn: sqlite3.Connection,
    game_id: str,
    records: List[Dict[str, Any]],
    mapping: Dict[str, str],
    options: SidequestImportCommitOptions,
) -> Tuple[int, int, int, List[str]]:
    warnings: List[str] = []
    existing_by_source: Dict[str, sqlite3.Row] = {}
    existing_by_name: Dict[str, sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM sq_tech_nodes WHERE game_id = ?", (game_id,)).fetchall():
        sk = str(row["source_key"] or "").strip()
        if sk:
            existing_by_source[sk] = row
        existing_by_name[str(row["name"]).strip().lower()] = row

    inserted = updated = skipped = 0
    for rec in records:
        if not _row_passes_filter(rec, options.filter_field, options.filter_contains):
            skipped += 1
            continue
        name = str(
            rec.get(mapping.get("name", ""))
            or rec.get("name")
            or rec.get("_row_key")
            or ""
        ).strip()[:120]
        if not name:
            skipped += 1
            continue
        tier = str(rec.get(mapping.get("tier", "")) or rec.get("tier") or "Age 1").strip()[:40]
        category = str(rec.get(mapping.get("category", "")) or rec.get("category") or "Buildings").strip()[:60]
        prereq = str(rec.get(mapping.get("prereq", "")) or rec.get("prereq") or "").strip()[:120]
        mat_sum = str(rec.get(mapping.get("material_summary", "")) or rec.get("material_summary") or "").strip()[:200]
        desc = str(rec.get(mapping.get("description", "")) or rec.get("description") or "").strip()[:400]
        raw_sk = str(rec.get(mapping.get("source_key", "")) or rec.get("source_key") or rec.get("_row_key") or _slugify(name)).strip()[:140]
        icon_url = str(rec.get("icon_url") or "").strip()[:240]

        match = existing_by_source.get(raw_sk) or existing_by_name.get(name.lower())
        if match is not None:
            # Preserves unlocked!
            conn.execute(
                """
                UPDATE sq_tech_nodes
                SET name = ?, tier = ?, category = ?, prereq = ?,
                    material_summary = ?, description = ?, source_key = ?, icon_url = ?
                WHERE id = ?
                """,
                (name, tier, category, prereq, mat_sum, desc, raw_sk, icon_url, match["id"]),
            )
            updated += 1
        else:
            tid = f"{game_id}-tech-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO sq_tech_nodes (
                    id, game_id, name, tier, category, prereq,
                    materials_required, material_summary, description, unlocked, source_key, icon_url
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, 0, ?, ?)
                """,
                (tid, game_id, name, tier, category, prereq, mat_sum, desc, raw_sk, icon_url),
            )
            inserted += 1

    return inserted, updated, skipped, warnings


def _upsert_quests(
    conn: sqlite3.Connection,
    game_id: str,
    records: List[Dict[str, Any]],
    mapping: Dict[str, str],
    options: SidequestImportCommitOptions,
) -> Tuple[int, int, int, List[str]]:
    warnings: List[str] = []
    existing_by_source: Dict[str, sqlite3.Row] = {}
    existing_by_title: Dict[str, sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM sq_quests WHERE game_id = ?", (game_id,)).fetchall():
        sk = str(row["source_key"] or "").strip()
        if sk:
            existing_by_source[sk] = row
        existing_by_title[str(row["title"]).strip().lower()] = row

    max_order_row = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mo FROM sq_quests WHERE game_id = ?",
        (game_id,),
    ).fetchone()
    next_order = int(max_order_row["mo"] if max_order_row else 0) + 1

    inserted = updated = skipped = 0
    for rec in records:
        if not _row_passes_filter(rec, options.filter_field, options.filter_contains):
            skipped += 1
            continue
        title = str(
            rec.get(mapping.get("title", ""))
            or rec.get("title")
            or rec.get("_row_key")
            or ""
        ).strip()[:140]
        if not title:
            skipped += 1
            continue

        qtype = str(rec.get(mapping.get("quest_type", "")) or rec.get("quest_type") or "side").strip().lower()[:32]
        if qtype not in ("main", "side", "shrine", "contract"):
            qtype = "main" if "main" in qtype else "side"
        act = str(rec.get(mapping.get("act_or_group", "")) or rec.get("act_or_group") or "Side Quest").strip()[:80]
        region = str(rec.get(mapping.get("region", "")) or rec.get("region") or options.default_region).strip()[:80]
        giver = str(rec.get(mapping.get("giver", "")) or rec.get("giver") or "").strip()[:80]
        prereq = str(rec.get(mapping.get("prereq", "")) or rec.get("prereq") or "").strip()[:140]
        rewards = str(rec.get(mapping.get("rewards", "")) or rec.get("rewards") or "").strip()[:200]
        notes = str(rec.get(mapping.get("notes", "")) or rec.get("notes") or "").strip()[:500]
        new_steps = _parse_quest_steps(rec.get(mapping.get("steps", "")) if mapping.get("steps") else rec.get("steps"))
        raw_sk = str(rec.get(mapping.get("source_key", "")) or rec.get("source_key") or rec.get("_row_key") or _slugify(title)).strip()[:140]

        match = existing_by_source.get(raw_sk) or existing_by_title.get(title.lower())
        if match is not None:
            # Preserve existing status, notes (if already filled), and per-step done flags!
            old_steps = json.loads(match["steps_json"] or "[]")
            done_by_text = {
                str(st.get("text") or "").strip().lower(): bool(st.get("done"))
                for st in old_steps
                if isinstance(st, dict)
            }
            merged_steps = (
                [
                    {"text": st["text"], "done": done_by_text.get(st["text"].strip().lower(), bool(st.get("done")))}
                    for st in new_steps
                ]
                if new_steps
                else old_steps
            )
            kept_notes = str(match["notes"] or "").strip() or notes
            conn.execute(
                """
                UPDATE sq_quests
                SET title = ?, quest_type = ?, act_or_group = ?, region = ?,
                    giver = ?, prereq = ?, rewards = ?, steps_json = ?, notes = ?, source_key = ?
                WHERE id = ?
                """,
                (title, qtype, act, region, giver, prereq, rewards, json.dumps(merged_steps), kept_notes, raw_sk, match["id"]),
            )
            updated += 1
        else:
            qid = f"{game_id}-q-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO sq_quests (
                    id, game_id, title, quest_type, act_or_group, region,
                    giver, prereq, rewards, status, steps_json, notes, sort_order, source_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_started', ?, ?, ?, ?)
                """,
                (qid, game_id, title, qtype, act, region, giver, prereq, rewards, json.dumps(new_steps), notes, next_order, raw_sk),
            )
            next_order += 1
            inserted += 1

    return inserted, updated, skipped, warnings


def commit_import_file(
    conn: sqlite3.Connection,
    game_id: str,
    raw_bytes: bytes,
    filename: str,
    options: SidequestImportCommitOptions,
    calibration: Optional[SidequestCoordCalibration] = None,
) -> SidequestImportCommitResponse:
    game_row = conn.execute("SELECT id FROM sq_games WHERE id = ?", (game_id,)).fetchone()
    if not game_row:
        raise ValueError(f"Game '{game_id}' not found.")

    detected_format, records, pack_data, warnings = parse_uploaded_records(raw_bytes, filename)

    if detected_format == "sidequest_pack" and pack_data is not None:
        section_counts: Dict[str, Dict[str, int]] = {}
        tot_ins = tot_upd = tot_skip = tot_del = 0

        if isinstance(pack_data.get("pins"), list):
            p_recs = [_flatten_props(it) for it in pack_data["pins"] if isinstance(it, dict)]
            _, _, p_map = infer_target_and_mapping(p_recs, "pins")
            ins, upd, skp, dlt, w = _upsert_pins(conn, game_id, p_recs, p_map, options, calibration)
            section_counts["pins"] = {"inserted": ins, "updated": upd, "skipped": skp, "deleted": dlt}
            tot_ins += ins
            tot_upd += upd
            tot_skip += skp
            tot_del += dlt
            warnings.extend(w)

        if isinstance(pack_data.get("recipes"), list):
            r_recs = [_flatten_props(it) for it in pack_data["recipes"] if isinstance(it, dict)]
            _, _, r_map = infer_target_and_mapping(r_recs, "recipes")
            ins, upd, skp, w = _upsert_recipes(conn, game_id, r_recs, r_map, options)
            section_counts["recipes"] = {"inserted": ins, "updated": upd, "skipped": skp}
            tot_ins += ins
            tot_upd += upd
            tot_skip += skp
            warnings.extend(w)

        if isinstance(pack_data.get("tech_nodes"), list):
            t_recs = [_flatten_props(it) for it in pack_data["tech_nodes"] if isinstance(it, dict)]
            _, _, t_map = infer_target_and_mapping(t_recs, "tech_nodes")
            ins, upd, skp, w = _upsert_tech_nodes(conn, game_id, t_recs, t_map, options)
            section_counts["tech_nodes"] = {"inserted": ins, "updated": upd, "skipped": skp}
            tot_ins += ins
            tot_upd += upd
            tot_skip += skp
            warnings.extend(w)

        if isinstance(pack_data.get("quests"), list):
            q_recs = [_flatten_props(it) for it in pack_data["quests"] if isinstance(it, dict)]
            _, _, q_map = infer_target_and_mapping(q_recs, "quests")
            ins, upd, skp, w = _upsert_quests(conn, game_id, q_recs, q_map, options)
            section_counts["quests"] = {"inserted": ins, "updated": upd, "skipped": skp}
            tot_ins += ins
            tot_upd += upd
            tot_skip += skp
            warnings.extend(w)

        _touch_game(conn, game_id)
        conn.commit()
        return SidequestImportCommitResponse(
            target_kind="pack",
            inserted=tot_ins,
            updated=tot_upd,
            skipped=tot_skip,
            deleted=tot_del,
            total_processed=tot_ins + tot_upd + tot_skip,
            section_counts=section_counts,
            warnings=warnings,
        )

    eff_kind, _, auto_mapping = infer_target_and_mapping(records, options.target_kind)
    merged_mapping = {**auto_mapping, **{k: v for k, v in (options.mapping or {}).items() if v}}

    deleted = 0
    if eff_kind == "pins":
        inserted, updated, skipped, deleted, w = _upsert_pins(conn, game_id, records, merged_mapping, options, calibration)
    elif eff_kind == "recipes":
        inserted, updated, skipped, w = _upsert_recipes(conn, game_id, records, merged_mapping, options)
    elif eff_kind == "tech_nodes":
        inserted, updated, skipped, w = _upsert_tech_nodes(conn, game_id, records, merged_mapping, options)
    elif eff_kind == "quests":
        inserted, updated, skipped, w = _upsert_quests(conn, game_id, records, merged_mapping, options)
    else:
        raise ValueError(f"Unsupported import target kind '{eff_kind}'.")

    warnings.extend(w)
    _touch_game(conn, game_id)
    conn.commit()
    return SidequestImportCommitResponse(
        target_kind=eff_kind,
        inserted=inserted,
        updated=updated,
        skipped=skipped,
        deleted=deleted,
        total_processed=len(records),
        warnings=warnings,
    )
