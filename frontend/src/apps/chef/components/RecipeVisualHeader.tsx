import React, { useEffect, useState } from "react";
import { Heart, Loader2, Sparkles } from "lucide-react";
import type { RecipeItem } from "../types";

interface Props {
  recipe: RecipeItem;
  heightClass?: string;
  badgeText?: string;
  onToggleFavorite?: (id: number, e: React.MouseEvent) => void;
  onGeneratePhoto?: (id: number, e: React.MouseEvent) => void;
  generatingPhoto?: boolean;
}

interface VisualTheme {
  gradient: string;
  accent: string;
  icon: "flame" | "herb" | "fish" | "pasta" | "chili" | "spice" | "pastry" | "skillet";
}

function pickCulinaryTheme(recipe: RecipeItem): VisualTheme {
  const blob = `${recipe.cuisine} ${recipe.category} ${recipe.title} ${recipe.tags.slice(0, 4).join(" ")}`.toLowerCase();

  if (recipe.category.toLowerCase() === "dessert" || /(cake|tart|pie|cookie|brownie|pastry|chocolate|berry|muffin|crepe)/.test(blob)) {
    return {
      gradient: "from-rose-950 via-purple-950/90 to-amber-950/80",
      accent: "#fda4af",
      icon: "pastry",
    };
  }
  if (/(salmon|shrimp|fish|cod|halibut|crab|lobster|tuna|scallop|seafood|mussel|clam|snapper)/.test(blob)) {
    return {
      gradient: "from-sky-950 via-cyan-950/90 to-slate-900",
      accent: "#67e8f9",
      icon: "fish",
    };
  }
  if (/(italian|pasta|risotto|ragu|pappardelle|gnocchi|pizza|lasagna|parmigiano|pesto|mediterranean|greek)/.test(blob)) {
    return {
      gradient: "from-red-950 via-orange-950/90 to-stone-900",
      accent: "#fdba74",
      icon: "pasta",
    };
  }
  if (/(asian|japanese|chinese|thai|korean|vietnamese|miso|ramen|teriyaki|stir-fry|stir fry|soy|ginger|sesame)/.test(blob)) {
    return {
      gradient: "from-indigo-950 via-slate-900 to-amber-950/75",
      accent: "#fcd34d",
      icon: "herb",
    };
  }
  if (/(mexican|taco|chili|chipotle|cajun|creole|jalapeno|spanish|paella|latin)/.test(blob)) {
    return {
      gradient: "from-orange-950 via-rose-950/85 to-emerald-950/70",
      accent: "#fb923c",
      icon: "chili",
    };
  }
  if (/(indian|curry|masala|tikka|biryani|middle eastern|moroccan|saffron|turmeric|cumin)/.test(blob)) {
    return {
      gradient: "from-amber-950 via-yellow-950/80 to-stone-900",
      accent: "#fbbf24",
      icon: "spice",
    };
  }
  if (/(steak|ribeye|short rib|beef|pork|grill|roast|cast iron|cast-iron|skillet|dutch oven|bacon)/.test(blob)) {
    return {
      gradient: "from-stone-950 via-orange-950/80 to-red-950/75",
      accent: "#f97316",
      icon: "skillet",
    };
  }
  return {
    gradient: "from-emerald-950 via-teal-950/85 to-slate-900",
    accent: "#6ee7b7",
    icon: "flame",
  };
}

const CulinaryWatermark: React.FC<{ icon: VisualTheme["icon"]; color: string }> = ({ icon, color }) => {
  return (
    <svg
      viewBox="0 0 120 80"
      className="w-24 h-16 opacity-20 select-none pointer-events-none"
      fill="none"
      stroke={color}
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <circle cx="60" cy="40" r="30" strokeOpacity="0.35" strokeDasharray="4 4" />
      {icon === "fish" && (
        <>
          <path d="M32 40c10-12 28-14 42-4 5-4 10-8 14-8-2 8-2 16 0 24-4 0-9-4-14-8-14 10-32 8-42-4z" />
          <circle cx="44" cy="38" r="1.8" fill={color} />
        </>
      )}
      {icon === "skillet" && (
        <>
          <circle cx="52" cy="40" r="18" />
          <circle cx="52" cy="40" r="12" strokeOpacity="0.45" />
          <line x1="70" y1="40" x2="94" y2="40" strokeWidth="3.2" />
        </>
      )}
      {icon === "pasta" && (
        <>
          <path d="M36 48c0 9 10 14 24 14s24-5 24-14H36z" />
          <path d="M40 42c6-6 14 2 20-4s14 2 20-4" />
          <path d="M42 35c5-4 11 2 18-3" />
        </>
      )}
      {(icon === "herb" || icon === "spice" || icon === "chili") && (
        <>
          <path d="M42 56c12-10 22-24 28-36" />
          <path d="M52 46c-8-2-12-10-8-16 8 0 12 6 8 16z" />
          <path d="M62 34c8-2 14-8 12-15-8 0-14 5-12 15z" />
        </>
      )}
      {(icon === "pastry" || icon === "flame") && (
        <>
          <path d="M60 18c9 10 15 17 15 26a15 15 0 1 1-30 0c0-6 4-12 8-17 1 5 4 7 7 7-2-6 0-11 0-16z" />
        </>
      )}
    </svg>
  );
};

export const RecipeVisualHeader: React.FC<Props> = ({
  recipe,
  heightClass = "h-36",
  badgeText,
  onToggleFavorite,
  onGeneratePhoto,
  generatingPhoto = false,
}) => {
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [recipe.image_url, recipe.id]);

  const rawImg = (recipe.image_url || "").trim();
  const hasRealPhoto = Boolean(rawImg && !rawImg.toLowerCase().includes("og-default") && !imgFailed);
  const theme = pickCulinaryTheme(recipe);

  return (
    <div className={`relative ${heightClass} w-full overflow-hidden bg-slate-950 group/visual`}>
      {hasRealPhoto ? (
        <img
          src={rawImg}
          alt={recipe.title}
          loading="lazy"
          onError={() => setImgFailed(true)}
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
        />
      ) : (
        <div
          className={`w-full h-full bg-gradient-to-br ${theme.gradient} flex items-center justify-center relative`}
        >
          <div
            className="absolute inset-0 opacity-25 pointer-events-none"
            style={{
              backgroundImage: `radial-gradient(circle at 20% 25%, ${theme.accent}33 0%, transparent 55%)`,
            }}
          />
          <CulinaryWatermark icon={theme.icon} color={theme.accent} />
        </div>
      )}

      {/* Bottom dark gradient scrim for crisp legibility */}
      <div className="absolute inset-0 bg-gradient-to-t from-[#0d1424]/90 via-black/15 to-black/35 pointer-events-none" />

      {/* Top-left badge: Match %, Cuisine, or Category */}
      <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5 max-w-[70%]">
        {badgeText ? (
          <span className="px-2 py-0.5 rounded-full bg-emerald-500/90 text-slate-950 font-bold text-[11px] shadow-sm truncate">
            {badgeText}
          </span>
        ) : (
          <span className="px-2 py-0.5 rounded-full bg-black/55 backdrop-blur-sm border border-white/10 text-slate-100 font-medium text-[11px] truncate">
            {recipe.cuisine || recipe.category}
          </span>
        )}
      </div>

      {/* Top-right actions: AI Dish Photo & Favorite Heart */}
      <div className="absolute top-2 right-2 flex items-center gap-1.5">
        {onGeneratePhoto && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onGeneratePhoto(recipe.id, e);
            }}
            disabled={generatingPhoto}
            title={hasRealPhoto ? "Regenerate AI dish photo" : "Generate AI dish photo (Gemini)"}
            className={`px-2 py-1 rounded-full backdrop-blur-md border text-[10px] font-semibold flex items-center gap-1 transition ${
              hasRealPhoto
                ? "opacity-0 group-hover/visual:opacity-100 group-hover:opacity-100 bg-black/60 border-white/15 text-orange-200 hover:bg-black/80"
                : "bg-black/55 border-orange-400/40 text-orange-200 hover:bg-orange-500 hover:text-slate-950"
            }`}
          >
            {generatingPhoto ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <Sparkles className="w-3 h-3" />
            )}
            <span>{generatingPhoto ? "..." : "AI Photo"}</span>
          </button>
        )}

        {onToggleFavorite && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onToggleFavorite(recipe.id, e);
            }}
            title={recipe.favorite ? "Remove from Favorites" : "Mark Favorite"}
            className={`p-1.5 rounded-full backdrop-blur-md border transition ${
              recipe.favorite
                ? "bg-rose-500/25 border-rose-400/50 text-rose-400"
                : "bg-black/50 border-white/15 text-slate-200 hover:text-rose-400 hover:border-rose-400/40"
            }`}
          >
            <Heart className={`w-3.5 h-3.5 ${recipe.favorite ? "fill-rose-400" : ""}`} />
          </button>
        )}
      </div>
    </div>
  );
};
