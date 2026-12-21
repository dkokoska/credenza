import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Camera,
  Check,
  Flashlight,
  Keyboard,
  Loader2,
  PackagePlus,
  RotateCcw,
  ScanBarcode,
  Sparkles,
  Undo2,
  Video,
  VideoOff,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import { PANTRY_CATEGORIES, type BarcodeLookupResult, type PantryItem } from "../types";
import { formatKitchenAmount } from "../utils";

interface Props {
  open: boolean;
  defaultLocation?: string;
  onClose: () => void;
  onStocked: () => Promise<void> | void;
}

interface SessionEntry {
  key: string;
  pantryItem: PantryItem;
  barcode: string;
  cached: boolean;
}

interface NativeBarcodeDetector {
  detect(source: HTMLVideoElement): Promise<Array<{ rawValue?: string }>>;
}

interface BarcodeDetectorCtor {
  new (options?: { formats?: string[] }): NativeBarcodeDetector;
}

const TARGET_LOCATIONS = ["Auto", "Pantry", "Fridge", "Freezer", "Spice Rack"] as const;
const PANTRY_LOCATIONS = ["Pantry", "Fridge", "Freezer", "Spice Rack"] as const;

function playBeepSound(): void {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(1046.5, ctx.currentTime);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.11);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.12);
    osc.onended = () => {
      void ctx.close().catch(() => {});
    };
  } catch {
    // ignore WebAudio restrictions
  }
}

export const PantryBarcodeScannerModal: React.FC<Props> = ({
  open,
  defaultLocation = "Auto",
  onClose,
  onStocked,
}) => {
  const initialTarget = (TARGET_LOCATIONS as readonly string[]).includes(defaultLocation)
    ? defaultLocation
    : "Auto";

  const [targetLocation, setTargetLocation] = useState<string>(initialTarget);
  const [autoAdd, setAutoAdd] = useState<boolean>(true);
  const [soundEnabled, setSoundEnabled] = useState<boolean>(true);

  const [manualCode, setManualCode] = useState("");
  const [busyStatus, setBusyStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [flashBanner, setFlashBanner] = useState<string | null>(null);

  // Camera viewfinder state
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraEngine, setCameraEngine] = useState<"native" | "zxing" | null>(null);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);

  // Pending review / unknown barcode form
  const [reviewItem, setReviewItem] = useState<{
    barcode: string;
    item_name: string;
    brand: string;
    amount: string;
    unit: string;
    location: string;
    aisle: string;
    category: string;
    serving_size: string;
    calories: number | null;
    protein_g: number | null;
    carbs_g: number | null;
    fat_g: number | null;
    fiber_g: number | null;
    sugar_g: number | null;
    sodium_mg: number | null;
    nutrition_source: string;
    expires_on: string;
    image_url: string;
    source: string;
    found: boolean;
  } | null>(null);

  const [sessionItems, setSessionItems] = useState<SessionEntry[]>([]);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const zxingStopRef = useRef<{ stop: () => void } | null>(null);
  const rafRef = useRef<number | null>(null);
  const lastScannedRef = useRef<{ code: string; at: number }>({ code: "", at: 0 });
  const inFlightCodeRef = useRef<string | null>(null);
  const manualInputRef = useRef<HTMLInputElement | null>(null);
  const autoStartedForOpenRef = useRef(false);

  const canAttemptLiveCamera =
    typeof window !== "undefined" &&
    Boolean(window.isSecureContext) &&
    Boolean(navigator.mediaDevices?.getUserMedia);

  const stopCamera = useCallback(() => {
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (zxingStopRef.current) {
      try {
        zxingStopRef.current.stop();
      } catch {
        // ignore stop errors
      }
      zxingStopRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        try {
          t.stop();
        } catch {
          // ignore track stop errors
        }
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
    setCameraEngine(null);
    setTorchSupported(false);
    setTorchOn(false);
  }, []);

  const signalScanSuccess = useCallback(() => {
    if (soundEnabled) playBeepSound();
    try {
      navigator.vibrate?.(40);
    } catch {
      // ignore on desktop
    }
  }, [soundEnabled]);

  const stockResolvedProduct = useCallback(
    async (payload: {
      barcode: string;
      item_name: string;
      brand?: string;
      amount?: number | null;
      unit?: string;
      location?: string;
      aisle?: string;
      category?: string;
      serving_size?: string;
      calories?: number | null;
      protein_g?: number | null;
      carbs_g?: number | null;
      fat_g?: number | null;
      fiber_g?: number | null;
      sugar_g?: number | null;
      sodium_mg?: number | null;
      nutrition_source?: string;
      expires_on?: string;
      remember_barcode?: boolean;
      cached?: boolean;
    }) => {
      const effectiveLocation =
        targetLocation !== "Auto" ? targetLocation : payload.location || "Pantry";
      const res = await chefApi.stockPantryBarcode({
        barcode: payload.barcode,
        item_name: payload.item_name,
        brand: payload.brand || "",
        amount: payload.amount ?? 1,
        unit: payload.unit || "",
        location: effectiveLocation,
        aisle: payload.aisle,
        category: payload.category,
        serving_size: payload.serving_size,
        calories: payload.calories,
        protein_g: payload.protein_g,
        carbs_g: payload.carbs_g,
        fat_g: payload.fat_g,
        fiber_g: payload.fiber_g,
        sugar_g: payload.sugar_g,
        sodium_mg: payload.sodium_mg,
        nutrition_source: payload.nutrition_source,
        expires_on: payload.expires_on ? payload.expires_on : undefined,
        remember_barcode: payload.remember_barcode ?? true,
      });
      setSessionItems((prev) => [
        {
          key: `${res.pantry_item.id}-${Date.now()}-${Math.random()}`,
          pantryItem: res.pantry_item,
          barcode: payload.barcode,
          cached: Boolean(payload.cached),
        },
        ...prev,
      ]);
      setFlashBanner(
        `Added ${res.pantry_item.item_name} → ${res.pantry_item.location}`
      );
      await onStocked();
    },
    [targetLocation, onStocked]
  );

  const applyLookupOutcome = useCallback(
    async (res: BarcodeLookupResult) => {
      if (res.found && res.item_name && autoAdd) {
        signalScanSuccess();
        await stockResolvedProduct({
          barcode: res.barcode,
          item_name: res.item_name,
          brand: res.brand,
          amount: res.amount ?? 1,
          unit: res.unit || "",
          location: res.location || "Pantry",
          aisle: res.aisle,
          category: res.category,
          serving_size: res.serving_size,
          calories: res.calories ?? null,
          protein_g: res.protein_g ?? null,
          carbs_g: res.carbs_g ?? null,
          fat_g: res.fat_g ?? null,
          fiber_g: res.fiber_g ?? null,
          sugar_g: res.sugar_g ?? null,
          sodium_mg: res.sodium_mg ?? null,
          nutrition_source: res.nutrition_source,
          cached: res.cached,
          remember_barcode: false,
        });
        setReviewItem(null);
        return;
      }

      if (res.found || res.item_name) {
        signalScanSuccess();
      }
      setReviewItem({
        barcode: res.barcode,
        item_name: res.item_name || "",
        brand: res.brand || "",
        amount: String(res.amount ?? 1),
        unit: res.unit || "",
        location:
          targetLocation !== "Auto"
            ? targetLocation
            : (PANTRY_LOCATIONS as readonly string[]).includes(res.location)
            ? res.location
            : "Pantry",
        aisle: res.aisle || "Other",
        category: res.category || "Other",
        serving_size: res.serving_size || "",
        calories: res.calories ?? null,
        protein_g: res.protein_g ?? null,
        carbs_g: res.carbs_g ?? null,
        fat_g: res.fat_g ?? null,
        fiber_g: res.fiber_g ?? null,
        sugar_g: res.sugar_g ?? null,
        sodium_mg: res.sodium_mg ?? null,
        nutrition_source: res.nutrition_source || "",
        expires_on: "",
        image_url: res.image_url || "",
        source: res.source || "manual",
        found: res.found,
      });
    },
    [autoAdd, signalScanSuccess, stockResolvedProduct, targetLocation]
  );

  const handleBarcodeDetected = useCallback(
    async (rawCode: string) => {
      const digits = rawCode.replace(/\D+/g, "");
      if (digits.length < 6 || digits.length > 14) return;

      const now = Date.now();
      if (
        lastScannedRef.current.code === digits &&
        now - lastScannedRef.current.at < 2200
      ) {
        return;
      }
      if (inFlightCodeRef.current === digits) return;

      lastScannedRef.current = { code: digits, at: now };
      inFlightCodeRef.current = digits;
      setError(null);
      setBusyStatus(`Looking up ${digits}...`);

      try {
        const res = await chefApi.lookupPantryBarcode(digits);
        await applyLookupOutcome(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : `Lookup failed for ${digits}`);
      } finally {
        inFlightCodeRef.current = null;
        setBusyStatus(null);
      }
    },
    [applyLookupOutcome]
  );

  const startCamera = useCallback(async () => {
    if (!canAttemptLiveCamera) {
      setCameraError(
        "Live video scanning requires HTTPS or localhost on tablet browsers. Use Snap Barcode Photo below — it works right over LAN HTTP!"
      );
      return;
    }
    stopCamera();
    setCameraError(null);
    setError(null);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      streamRef.current = stream;
      const track = stream.getVideoTracks()[0];
      if (track && typeof track.getCapabilities === "function") {
        const caps = track.getCapabilities() as MediaTrackCapabilities & { torch?: boolean };
        setTorchSupported(Boolean(caps?.torch));
      }

      const videoEl = videoRef.current;
      if (!videoEl) {
        stopCamera();
        return;
      }
      videoEl.srcObject = stream;
      setCameraActive(true);
      try {
        await videoEl.play();
      } catch {
        // Chrome may throw AbortError if another play occurs during state flush; retry next frame
        setTimeout(() => {
          void videoRef.current?.play().catch(() => {});
        }, 50);
      }

      const NativeDetector = (
        window as unknown as { BarcodeDetector?: BarcodeDetectorCtor }
      ).BarcodeDetector;

      if (NativeDetector) {
        setCameraEngine("native");
        const detector = new NativeDetector({
          formats: ["upc_a", "upc_e", "ean_13", "ean_8", "code_128", "code_39"],
        });
        let lastProbe = 0;
        const tick = async (ts: number) => {
          if (!streamRef.current || !videoRef.current) return;
          if (ts - lastProbe > 160 && videoRef.current.readyState >= 2) {
            lastProbe = ts;
            try {
              const codes = await detector.detect(videoRef.current);
              const hit = codes.find((c) => Boolean(c.rawValue));
              if (hit?.rawValue) {
                void handleBarcodeDetected(hit.rawValue);
              }
            } catch {
              // ignore frame errors
            }
          }
          rafRef.current = requestAnimationFrame(tick);
        };
        rafRef.current = requestAnimationFrame(tick);
        return;
      }

      setCameraEngine("zxing");
      const { BrowserMultiFormatReader } = await import("@zxing/browser");
      const reader = new BrowserMultiFormatReader();
      const controls = await reader.decodeFromStream(stream, videoEl, (result) => {
        if (result) {
          void handleBarcodeDetected(result.getText());
        }
      });
      zxingStopRef.current = controls;
    } catch (err) {
      stopCamera();
      setCameraError(
        err instanceof Error
          ? `${err.message}. You can still use Snap Barcode Photo or type the UPC below.`
          : "Could not start camera. Use Snap Barcode Photo or manual UPC below."
      );
    }
  }, [canAttemptLiveCamera, handleBarcodeDetected, stopCamera]);

  useEffect(() => {
    if (!open) {
      autoStartedForOpenRef.current = false;
      stopCamera();
      return;
    }
    setTargetLocation(
      (TARGET_LOCATIONS as readonly string[]).includes(defaultLocation) ? defaultLocation : "Auto"
    );
    setError(null);
    setCameraError(null);

    if (canAttemptLiveCamera && !autoStartedForOpenRef.current) {
      autoStartedForOpenRef.current = true;
      void startCamera();
    } else if (!canAttemptLiveCamera) {
      setTimeout(() => {
        manualInputRef.current?.focus();
      }, 100);
    }
    return () => {
      stopCamera();
    };
  }, [open, defaultLocation, canAttemptLiveCamera, startCamera, stopCamera]);

  useEffect(() => {
    if (cameraActive && streamRef.current && videoRef.current) {
      if (videoRef.current.srcObject !== streamRef.current) {
        videoRef.current.srcObject = streamRef.current;
      }
      if (videoRef.current.paused) {
        void videoRef.current.play().catch(() => {});
      }
    }
  }, [cameraActive]);

  const handleToggleTorch = async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track) return;
    const next = !torchOn;
    try {
      await track.applyConstraints({
        advanced: [{ torch: next } as MediaTrackConstraintSet & { torch: boolean }],
      });
      setTorchOn(next);
    } catch {
      setTorchSupported(false);
    }
  };

  const handleSnapBarcodePhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    setBusyStatus("Decoding barcode photo...");

    const objUrl = URL.createObjectURL(file);
    try {
      // Tier 1: Fast local ZXing photo decode directly on the tablet/browser
      try {
        const { BrowserMultiFormatReader } = await import("@zxing/browser");
        const reader = new BrowserMultiFormatReader();
        const result = await reader.decodeFromImageUrl(objUrl);
        if (result?.getText()) {
          await handleBarcodeDetected(result.getText());
          return;
        }
      } catch {
        // Fall through cleanly to Vision LLM server fallback
      }

      // Tier 2: Local Vision LLM reads blurry barcode digits / product label
      setBusyStatus("Reading label / UPC via Vision...");
      const res = await chefApi.scanBarcodePhoto(file);
      await applyLookupOutcome(res);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not read barcode from photo. Try entering the digits below."
      );
    } finally {
      URL.revokeObjectURL(objUrl);
      setBusyStatus(null);
    }
  };

  const handleManualLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    const digits = manualCode.replace(/\D+/g, "");
    if (!digits) return;
    setManualCode("");
    await handleBarcodeDetected(digits);
    manualInputRef.current?.focus();
  };

  const handleSaveReviewItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewItem || !reviewItem.item_name.trim()) return;
    setError(null);
    setBusyStatus("Stocking item...");
    try {
      await stockResolvedProduct({
        barcode: reviewItem.barcode,
        item_name: reviewItem.item_name.trim(),
        brand: reviewItem.brand,
        amount: reviewItem.amount ? Number(reviewItem.amount) : 1,
        unit: reviewItem.unit.trim(),
        location: reviewItem.location,
        aisle: reviewItem.aisle,
        category: reviewItem.category,
        serving_size: reviewItem.serving_size,
        calories: reviewItem.calories,
        protein_g: reviewItem.protein_g,
        carbs_g: reviewItem.carbs_g,
        fat_g: reviewItem.fat_g,
        fiber_g: reviewItem.fiber_g,
        sugar_g: reviewItem.sugar_g,
        sodium_mg: reviewItem.sodium_mg,
        nutrition_source: reviewItem.nutrition_source,
        expires_on: reviewItem.expires_on.trim(),
        remember_barcode: Boolean(reviewItem.barcode),
        cached: false,
      });
      setReviewItem(null);
      manualInputRef.current?.focus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed stocking scanned item");
    } finally {
      setBusyStatus(null);
    }
  };

  const handleUndoSessionItem = async (entry: SessionEntry) => {
    try {
      await chefApi.deletePantryItem(entry.pantryItem.id);
      setSessionItems((prev) => prev.filter((x) => x.key !== entry.key));
      await onStocked();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed undoing item");
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4">
      <div className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-xl w-full max-h-[92vh] flex flex-col shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-4 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-emerald-500/15 border border-emerald-500/35 text-emerald-300">
              <ScanBarcode className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-sm sm:text-base font-bold text-slate-100">
                Pantry Barcode Scanner
              </h2>
              <p className="text-[11px] text-slate-400">
                Zap groceries on your tablet camera, snap a label, or type/scan UPCs
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSoundEnabled((v) => !v)}
              className="p-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300"
              title={soundEnabled ? "Mute scan beep" : "Enable scan beep"}
            >
              {soundEnabled ? <Volume2 className="w-4 h-4 text-emerald-300" /> : <VolumeX className="w-4 h-4 text-slate-500" />}
            </button>
            <button
              type="button"
              onClick={() => {
                stopCamera();
                onClose();
              }}
              className="p-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Scrollable Body */}
        <div className="p-4 space-y-4 overflow-y-auto">
          {/* Shelf Target + Rapid Auto-Add Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-900/60 border border-slate-800 rounded-xl p-2.5">
            <div className="flex flex-wrap items-center gap-1">
              {TARGET_LOCATIONS.map((loc) => (
                <button
                  key={loc}
                  type="button"
                  onClick={() => setTargetLocation(loc)}
                  className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                    targetLocation === loc
                      ? "bg-emerald-500 text-slate-950"
                      : "bg-slate-950/80 text-slate-300 hover:text-white"
                  }`}
                >
                  {loc === "Auto" ? "Auto Shelf" : loc}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setAutoAdd((v) => !v)}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition flex items-center gap-1.5 ${
                autoAdd
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                  : "bg-slate-950 border-slate-700 text-slate-300"
              }`}
              title="When enabled, recognized barcodes stock automatically without tapping Save"
            >
              <Check className="w-3.5 h-3.5" />
              {autoAdd ? "Auto-Add On" : "Review First"}
            </button>
          </div>

          {/* Tier 1 + 2: Single Persistent Live Camera Viewfinder + HTTP-safe Photo Snap */}
          <div className="space-y-2.5">
            <div
              className={
                cameraActive
                  ? "relative rounded-2xl overflow-hidden bg-black border border-emerald-500/40 h-52 sm:h-64"
                  : "hidden"
              }
            >
              <video
                ref={videoRef}
                playsInline
                muted
                autoPlay
                className="w-full h-full object-cover"
              />
              {/* Viewfinder targeting box */}
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <div className="w-4/5 max-w-xs h-20 sm:h-24 rounded-xl border-2 border-emerald-400/80 shadow-[0_0_0_9999px_rgba(2,6,23,0.42)] relative">
                  <div className="absolute inset-x-3 top-1/2 h-0.5 bg-rose-400/85" />
                </div>
              </div>
              {cameraEngine && (
                <div className="pointer-events-none absolute top-2.5 left-2.5 px-2 py-0.5 rounded-full bg-slate-950/80 border border-emerald-500/35 text-[10px] font-semibold text-emerald-300">
                  {cameraEngine === "native" ? "Live · Native" : "Live · ZXing"}
                </div>
              )}
              <div className="absolute top-2.5 right-2.5 flex items-center gap-1.5">
                {torchSupported && (
                  <button
                    type="button"
                    onClick={handleToggleTorch}
                    className={`p-2 rounded-xl border text-xs ${
                      torchOn
                        ? "bg-amber-500 text-slate-950 border-amber-400"
                        : "bg-slate-950/80 text-slate-200 border-slate-700"
                    }`}
                    title="Toggle flashlight"
                  >
                    <Flashlight className="w-4 h-4" />
                  </button>
                )}
                <label
                  className="cursor-pointer px-2.5 py-1.5 rounded-xl bg-slate-950/85 border border-cyan-500/40 text-xs font-semibold text-cyan-200 flex items-center gap-1"
                  title="Take high-res photo instead"
                >
                  <Camera className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Snap Photo</span>
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    onChange={handleSnapBarcodePhoto}
                    className="hidden"
                  />
                </label>
                <button
                  type="button"
                  onClick={stopCamera}
                  className="px-3 py-1.5 rounded-xl bg-slate-950/85 border border-slate-700 text-xs font-semibold text-slate-200 flex items-center gap-1.5"
                >
                  <VideoOff className="w-3.5 h-3.5 text-rose-400" />
                  Stop
                </button>
              </div>
            </div>

            {!cameraActive && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {canAttemptLiveCamera ? (
                  <button
                    type="button"
                    onClick={startCamera}
                    className="py-3 px-4 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs sm:text-sm flex items-center justify-center gap-2 transition min-h-[48px]"
                  >
                    <Video className="w-4 h-4" />
                    Start Live Camera Scan
                  </button>
                ) : (
                  <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200/90 flex items-start gap-2">
                    <Camera className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
                    <span>
                      Tablet browsers block live video over plain <code className="font-mono">http://</code>. Use <strong>Snap Barcode Photo</strong> to use your tablet camera directly!
                    </span>
                  </div>
                )}

                <label className="cursor-pointer py-3 px-4 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-100 font-bold text-xs sm:text-sm flex items-center justify-center gap-2 transition min-h-[48px]">
                  <Camera className="w-4 h-4 text-cyan-300" />
                  Snap Barcode Photo
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    onChange={handleSnapBarcodePhoto}
                    className="hidden"
                  />
                </label>
              </div>
            )}

            {cameraError && (
              <div className="px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
                {cameraError}
              </div>
            )}
          </div>

          {/* Tier 3: Manual / Bluetooth UPC Input */}
          <form onSubmit={handleManualLookup} className="flex items-center gap-2">
            <div className="relative flex-1">
              <Keyboard className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                ref={manualInputRef}
                type="text"
                inputMode="numeric"
                placeholder="Type or zap UPC / EAN barcode (e.g. 0041196010121)..."
                value={manualCode}
                onChange={(e) => setManualCode(e.target.value)}
                className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-slate-900 border border-slate-700 focus:border-emerald-500/60 focus:outline-none text-xs sm:text-sm text-slate-100"
              />
            </div>
            <button
              type="submit"
              disabled={!manualCode.trim() || Boolean(busyStatus)}
              className="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-xs sm:text-sm font-semibold text-slate-100 min-h-[44px]"
            >
              Lookup
            </button>
          </form>

          {busyStatus && (
            <div className="px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-cyan-200 flex items-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              {busyStatus}
            </div>
          )}

          {flashBanner && (
            <div className="px-3.5 py-2 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-xs font-semibold text-emerald-200 flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5">
                <Check className="w-4 h-4 text-emerald-400" />
                {flashBanner}
              </span>
              <button
                type="button"
                onClick={() => setFlashBanner(null)}
                className="text-emerald-400 hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {error && (
            <div className="px-3.5 py-2 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-200 flex items-center justify-between gap-2">
              <span>{error}</span>
              <button type="button" onClick={() => setError(null)} className="text-rose-400 hover:text-white">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {/* Unknown / Review Confirmation Form */}
          {reviewItem && (
            <form
              onSubmit={handleSaveReviewItem}
              className="bg-slate-900/90 border border-emerald-500/35 rounded-2xl p-3.5 space-y-3"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5 min-w-0">
                  {reviewItem.image_url && (
                    <img
                      src={reviewItem.image_url}
                      alt={reviewItem.item_name || reviewItem.barcode}
                      onError={(e) => {
                        e.currentTarget.classList.add("hidden");
                      }}
                      className="w-11 h-11 rounded-lg object-cover bg-slate-950 border border-slate-800 shrink-0"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-emerald-300 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5" />
                      {reviewItem.found
                        ? `Matched Product (${reviewItem.source})`
                        : reviewItem.barcode
                        ? `Unknown Barcode ${reviewItem.barcode} — Teach Credenza`
                        : "Confirm Item"}
                    </div>
                    {reviewItem.barcode && (
                      <div className="text-[11px] font-mono text-slate-400">
                        UPC {reviewItem.barcode}
                      </div>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setReviewItem(null)}
                  className="text-slate-400 hover:text-white"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                <input
                  type="text"
                  required
                  placeholder="Product name (e.g. Rao's Marinara Sauce)"
                  value={reviewItem.item_name}
                  onChange={(e) =>
                    setReviewItem((prev) => (prev ? { ...prev, item_name: e.target.value } : prev))
                  }
                  className="sm:col-span-6 px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="number"
                  step="any"
                  placeholder="Qty"
                  value={reviewItem.amount}
                  onChange={(e) =>
                    setReviewItem((prev) => (prev ? { ...prev, amount: e.target.value } : prev))
                  }
                  className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="text"
                  placeholder="Unit"
                  value={reviewItem.unit}
                  onChange={(e) =>
                    setReviewItem((prev) => (prev ? { ...prev, unit: e.target.value } : prev))
                  }
                  className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100"
                />
                <select
                  value={reviewItem.location}
                  onChange={(e) =>
                    setReviewItem((prev) => (prev ? { ...prev, location: e.target.value } : prev))
                  }
                  className="sm:col-span-2 px-2 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100"
                >
                  {PANTRY_LOCATIONS.map((loc) => (
                    <option key={loc} value={loc}>
                      {loc}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={reviewItem.category}
                    onChange={(e) =>
                      setReviewItem((prev) => (prev ? { ...prev, category: e.target.value } : prev))
                    }
                    className="px-2.5 py-1.5 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-200"
                    title="Pantry category"
                  >
                    {PANTRY_CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                  <input
                    type="date"
                    value={reviewItem.expires_on}
                    onChange={(e) =>
                      setReviewItem((prev) => (prev ? { ...prev, expires_on: e.target.value } : prev))
                    }
                    title="Optional expiration date"
                    className="px-2.5 py-1.5 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-200"
                  />
                </div>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
                >
                  <PackagePlus className="w-4 h-4" />
                  {reviewItem.barcode ? "Stock & Remember Barcode" : "Stock Item"}
                </button>
              </div>
              {reviewItem.calories != null && (
                <div className="flex flex-wrap items-center gap-2 px-2.5 py-1.5 rounded-xl bg-slate-950/70 border border-slate-800 text-[11px] text-slate-300 tabular-nums">
                  <span className="font-semibold text-amber-300">{reviewItem.calories} kcal</span>
                  <span>·</span>
                  <span>{reviewItem.protein_g ?? "—"}g P</span>
                  <span>·</span>
                  <span>{reviewItem.carbs_g ?? "—"}g C</span>
                  <span>·</span>
                  <span>{reviewItem.fat_g ?? "—"}g F</span>
                  {reviewItem.serving_size && (
                    <span className="text-slate-500">per {reviewItem.serving_size}</span>
                  )}
                </div>
              )}
            </form>
          )}

          {/* Session Scanned Feed */}
          {sessionItems.length > 0 && (
            <div className="bg-slate-950/60 border border-slate-800 rounded-2xl overflow-hidden">
              <div className="px-3.5 py-2 bg-slate-900/80 border-b border-slate-800 flex items-center justify-between text-xs">
                <span className="font-bold text-emerald-300">
                  Scanned This Session ({sessionItems.length})
                </span>
                <button
                  type="button"
                  onClick={() => setSessionItems([])}
                  className="text-[11px] text-slate-400 hover:text-slate-200 flex items-center gap-1"
                >
                  <RotateCcw className="w-3 h-3" /> Clear Feed
                </button>
              </div>
              <div className="divide-y divide-slate-800/70 max-h-48 overflow-y-auto">
                {sessionItems.map((entry) => {
                  const qty = formatKitchenAmount(entry.pantryItem.amount);
                  return (
                    <div
                      key={entry.key}
                      className="px-3.5 py-2 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-semibold text-slate-100 truncate">
                          {entry.pantryItem.item_name}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {[qty, entry.pantryItem.unit].filter(Boolean).join(" ") || "1"} ·{" "}
                          {entry.pantryItem.location}
                          {entry.cached ? " · cached" : ""}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleUndoSessionItem(entry)}
                        className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-rose-500/20 text-[11px] text-slate-300 hover:text-rose-200 flex items-center gap-1 shrink-0"
                        title="Remove from pantry"
                      >
                        <Undo2 className="w-3 h-3" />
                        Undo
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
