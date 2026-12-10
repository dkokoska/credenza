import React from "react";
import { Globe, Image as ImageIcon, Upload, X } from "lucide-react";
import { sidequestApi } from "../../api";
import type { SidequestGameSummary } from "../../types";

export interface PinSwatch {
  dot: string;
  chip: string;
  label: string;
}

interface DraftPinModalProps {
  coords: { x: number; y: number };
  pinGroupOptions: string[];
  colorSwatches: Record<string, PinSwatch>;
  draftTitle: string;
  setDraftTitle: (v: string) => void;
  draftGroup: string;
  setDraftGroup: (v: string) => void;
  draftCat: string;
  setDraftCat: (v: string) => void;
  draftRegion: string;
  setDraftRegion: (v: string) => void;
  draftColor: string;
  setDraftColor: (v: string) => void;
  draftDesc: string;
  setDraftDesc: (v: string) => void;
  onCancel: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export const DraftCustomPinModal: React.FC<DraftPinModalProps> = ({
  coords,
  pinGroupOptions,
  colorSwatches,
  draftTitle,
  setDraftTitle,
  draftGroup,
  setDraftGroup,
  draftCat,
  setDraftCat,
  draftRegion,
  setDraftRegion,
  draftColor,
  setDraftColor,
  draftDesc,
  setDraftDesc,
  onCancel,
  onSubmit,
}) => (
  <div className="fixed inset-0 z-[60] bg-slate-950/75 flex items-center justify-center p-4">
    <form
      onSubmit={onSubmit}
      className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
    >
      <div className="text-sm font-bold text-slate-100">
        Add Map Pin at ({Math.round(coords.x)}, {Math.round(coords.y)})
      </div>
      <input
        required
        autoFocus
        placeholder="Pin Title (e.g. Secret Cave, Boss Spawn)"
        value={draftTitle}
        onChange={(e) => setDraftTitle(e.target.value)}
        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
      />
      <div className="grid grid-cols-2 gap-2">
        <select
          value={draftGroup}
          onChange={(e) => setDraftGroup(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
        >
          {pinGroupOptions.map((grp) => (
            <option key={grp} value={grp}>
              {grp}
            </option>
          ))}
        </select>
        <input
          placeholder="Category (e.g. Resource, Landmark)"
          value={draftCat}
          onChange={(e) => setDraftCat(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
        />
      </div>
      <input
        placeholder="Region (optional)"
        value={draftRegion}
        onChange={(e) => setDraftRegion(e.target.value)}
        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
      />
      <div className="flex items-center justify-between">
        <span className="text-slate-400">Marker Color:</span>
        <div className="flex items-center gap-2">
          {Object.entries(colorSwatches).map(([key, sw]) => (
            <button
              key={key}
              type="button"
              onClick={() => setDraftColor(key)}
              className={`w-5 h-5 rounded-full ${sw.chip} ${
                draftColor === key ? "ring-2 ring-white" : "opacity-60"
              }`}
            />
          ))}
        </div>
      </div>
      <textarea
        rows={2}
        placeholder="Description or notes"
        value={draftDesc}
        onChange={(e) => setDraftDesc(e.target.value)}
        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
      />
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
        >
          Cancel
        </button>
        <button
          type="submit"
          className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
        >
          Save Pin
        </button>
      </div>
    </form>
  </div>
);

interface MapSourceModalProps {
  game: SidequestGameSummary;
  embedPresets: { label: string; url: string }[];
  mapModalTab: "embed" | "image";
  setMapModalTab: (tab: "embed" | "image") => void;
  embedUrlInput: string;
  setEmbedUrlInput: (v: string) => void;
  mapUrlInput: string;
  setMapUrlInput: (v: string) => void;
  uploadingMap: boolean;
  setUploadingMap: (v: boolean) => void;
  mapError: string | null;
  setMapError: (v: string | null) => void;
  onApplyEmbedUrl: (e: React.FormEvent) => void;
  onApplyMapUrl: (e: React.FormEvent) => void;
  onUploadFile: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onGameUpdated: (g: SidequestGameSummary) => void;
  onClose: () => void;
}

export const MapSourceModal: React.FC<MapSourceModalProps> = ({
  game,
  embedPresets,
  mapModalTab,
  setMapModalTab,
  embedUrlInput,
  setEmbedUrlInput,
  mapUrlInput,
  setMapUrlInput,
  uploadingMap,
  setUploadingMap,
  mapError,
  setMapError,
  onApplyEmbedUrl,
  onApplyMapUrl,
  onUploadFile,
  onGameUpdated,
  onClose,
}) => (
  <div className="fixed inset-0 z-[60] bg-slate-950/75 flex items-center justify-center p-4">
    <div className="w-full max-w-lg bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3.5 text-xs">
      <div className="flex items-center justify-between">
        <span className="text-sm font-bold text-slate-100">Map Source &amp; Live Embed</span>
        <button type="button" onClick={onClose} className="text-slate-400">
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
        <button
          type="button"
          onClick={() => {
            setMapModalTab("embed");
            setMapError(null);
          }}
          className={`px-3 py-1 rounded-md font-semibold flex items-center gap-1.5 ${
            mapModalTab === "embed" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400"
          }`}
        >
          <Globe className="w-3.5 h-3.5" /> Live Web Embed (MapGenie)
        </button>
        <button
          type="button"
          onClick={() => {
            setMapModalTab("image");
            setMapError(null);
          }}
          className={`px-3 py-1 rounded-md font-semibold flex items-center gap-1.5 ${
            mapModalTab === "image" ? "bg-amber-500/20 text-amber-200" : "text-slate-400"
          }`}
        >
          <ImageIcon className="w-3.5 h-3.5" /> Upload / Image URL
        </button>
      </div>

      {mapModalTab === "embed" ? (
        <form onSubmit={onApplyEmbedUrl} className="space-y-3">
          <p className="text-[11px] text-slate-400">
            Paste any MapGenie map URL or full <code className="text-slate-300">&lt;iframe&gt;</code> embed code. MapGenie URLs automatically normalize to <code className="text-cyan-300">?embed=light</code> for reliable inline embedding.
          </p>
          <div className="flex flex-wrap gap-1.5">
            {embedPresets.map((pr) => (
              <button
                key={pr.label}
                type="button"
                onClick={() => setEmbedUrlInput(pr.url)}
                className="px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[10px] text-cyan-200"
              >
                {pr.label}
              </button>
            ))}
          </div>
          <textarea
            rows={2}
            value={embedUrlInput}
            onChange={(e) => setEmbedUrlInput(e.target.value)}
            placeholder="https://mapgenie.io/palworld/maps/palpagos-islands?embed=light"
            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          />
          {mapError && <div className="text-rose-400 text-[11px]">{mapError}</div>}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={uploadingMap}
              className="px-3.5 py-1.5 rounded-lg bg-cyan-500 text-slate-950 font-bold"
            >
              Load Live Embed
            </button>
          </div>
        </form>
      ) : (
        <div className="space-y-3">
          <p className="text-[11px] text-slate-400">
            Upload a PNG/JPG/WebP screenshot of your game map or paste a direct image URL. (Webpage links pasted here automatically open in Live Web Embed instead.)
          </p>
          <label className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-dashed border-amber-500/45 bg-amber-500/5 hover:bg-amber-500/10 cursor-pointer text-amber-200 font-semibold">
            <Upload className="w-4 h-4" />
            {uploadingMap ? "Uploading..." : "Choose PNG / JPG / WebP Image (max 32 MB — ideal for 4K FModel maps)"}
            <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={onUploadFile} />
          </label>
          <form onSubmit={onApplyMapUrl} className="space-y-2 pt-1">
            <input
              value={mapUrlInput}
              onChange={(e) => setMapUrlInput(e.target.value)}
              placeholder="Direct image URL (.png / .jpg / .webp) or leave blank for built-in vector map"
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            {mapError && <div className="text-rose-400 text-[11px]">{mapError}</div>}
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={async () => {
                  setUploadingMap(true);
                  try {
                    const updated = await sidequestApi.updateGame(game.id, {
                      map_image_url: "",
                      map_mode: game.map_mode === "bellwright_svg" ? "bellwright_svg" : "grid",
                    });
                    onGameUpdated(updated);
                    onClose();
                  } finally {
                    setUploadingMap(false);
                  }
                }}
                className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-amber-200 font-semibold"
              >
                Reset to Built-In Vector Map
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={uploadingMap}
                  className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
                >
                  Apply Map
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  </div>
);
