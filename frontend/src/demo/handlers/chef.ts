import type {
  BarcodeLookupResult,
  ChefGuideItem,
  ChefLibraryStats,
  ChefOverview,
  ChefReferenceData,
  ChefSettings,
  ChefVideoItem,
  ChefVideosFeedResponse,
  ChefYouTubeChannel,
  CollectionItem,
  DinnerHopperResponse,
  DiscoveryResponse,
  GroceryItem,
  MealPlanEntryItem,
  PantryItem,
  RecipeDraft,
  RecipeItem,
  SimilarRecipesResponse,
  TonightMatchResponse,
  ZeroWastePlanResponse,
} from "../../apps/chef/types";
import { getDemoCardSvg } from "../demoMedia";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface ChefDemoState {
  recipes: RecipeItem[];
  plan: MealPlanEntryItem[];
  groceries: GroceryItem[];
  pantry: PantryItem[];
  collections: CollectionItem[];
  guides: ChefGuideItem[];
  schoolChannels?: ChefYouTubeChannel[];
  savedVideoIds?: string[];
  settings: ChefSettings;
}

function buildInitialChefState(): ChefDemoState {
  const now = nowIso();
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);

  const recipes: RecipeItem[] = [
    {
      id: 1,
      title: "Miso Butter Seared Salmon",
      subtitle: "Crisp skin, caramelized white miso glaze & charred scallions",
      description: "A 20-minute weeknight staple combining high heat searing with umami miso-maple butter.",
      cuisine: "Japanese-American",
      category: "Dinner",
      servings: 2,
      prep_minutes: 10,
      cook_minutes: 10,
      total_minutes: 20,
      ingredients: [
        { amount: 2, unit: "fillets", item: "salmon fillets", prep: "skin-on, patted dry", aisle: "Seafood" },
        { amount: 2, unit: "tbsp", item: "white miso paste", prep: "", aisle: "International" },
        { amount: 2, unit: "tbsp", item: "unsalted butter", prep: "softened", aisle: "Dairy" },
        { amount: 1, unit: "tbsp", item: "maple syrup", prep: "", aisle: "Pantry" },
        { amount: 4, unit: "stalks", item: "scallions", prep: "trimmed", aisle: "Produce" },
      ],
      steps: [
        { step_num: 1, instruction: "Whisk softened butter, white miso, and maple syrup in a small bowl until glossy.", duration_sec: 120, tip: "Room-temp butter emulsifies cleanly." },
        { step_num: 2, instruction: "Sear salmon skin-side down in a cast-iron skillet over medium-high heat for 4–5 minutes until crisp.", duration_sec: 270, tip: "Press gently for the first 15 seconds to keep skin flat." },
        { step_num: 3, instruction: "Flip fillets, spoon miso butter on top, blister scallions alongside for 2 minutes, and baste before serving.", duration_sec: 150 },
      ],
      tags: ["High Protein", "30-Min", "Cast Iron"],
      equipment: ["Cast Iron Skillet", "Fish Spatula"],
      calories: 520,
      protein_g: 42,
      carbs_g: 12,
      fat_g: 32,
      source_type: "editorial",
      source_url: "",
      image_url: getDemoCardSvg("Miso Butter Salmon", "20 MIN · 42G PROTEIN", "#f59e0b"),
      notes: "Serve over steamed jasmine rice or garlic bok choy.",
      favorite: true,
      rating: 5,
      cook_count: 4,
      last_cooked_at: now,
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      title: "Rigatoni alla Vodka with Calabrian Chili",
      subtitle: "Silky tomato cream emulsion with toasted garlic & basil",
      description: "Restaurateur-style spicy vodka sauce built on double-concentrated tomato paste and starchy pasta water.",
      cuisine: "Italian",
      category: "Dinner",
      servings: 4,
      prep_minutes: 10,
      cook_minutes: 18,
      total_minutes: 28,
      ingredients: [
        { amount: 1, unit: "lb", item: "rigatoni", prep: "", aisle: "Pasta & Grains" },
        { amount: 4.5, unit: "oz", item: "tomato paste", prep: "", aisle: "Canned Goods" },
        { amount: 0.75, unit: "cup", item: "heavy cream", prep: "", aisle: "Dairy" },
        { amount: 1, unit: "tsp", item: "Calabrian chili paste", prep: "", aisle: "Pantry" },
        { amount: 0.5, unit: "cup", item: "parmesan cheese", prep: "finely grated", aisle: "Dairy" },
      ],
      steps: [
        { step_num: 1, instruction: "Cook tomato paste and minced shallots in olive oil 5 minutes until darkened brick red.", duration_sec: 300 },
        { step_num: 2, instruction: "Boil rigatoni 2 minutes short of al dente; reserve 1 cup pasta water.", duration_sec: 480 },
        { step_num: 3, instruction: "Deglaze skillet with cream and pasta water, then toss rigatoni and grated parmesan off-heat.", duration_sec: 180 },
      ],
      tags: ["Pasta", "Crowd Pleaser", "30-Min"],
      equipment: ["Dutch Oven", "Box Grater"],
      calories: 610,
      protein_g: 22,
      carbs_g: 74,
      fat_g: 24,
      source_type: "editorial",
      source_url: "",
      image_url: getDemoCardSvg("Rigatoni alla Vodka", "ITALIAN · 28 MIN", "#fb7185"),
      notes: "Do not skip emulsifying the parmesan off heat.",
      favorite: true,
      rating: 5,
      cook_count: 3,
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      title: "Crispy Skin Chicken Thighs & Herb Pan Jus",
      subtitle: "Cold-pan start renders shatteringly crisp skin",
      description: "Minimal-ingredient French bistro dinner pairing crispy thighs with a lemon-thyme pan sauce.",
      cuisine: "French",
      category: "Dinner",
      servings: 4,
      prep_minutes: 8,
      cook_minutes: 24,
      total_minutes: 32,
      ingredients: [
        { amount: 4, unit: "thighs", item: "bone-in chicken thighs", prep: "seasoned", aisle: "Meat" },
        { amount: 0.5, unit: "cup", item: "chicken stock", prep: "", aisle: "Pantry" },
        { amount: 2, unit: "sprigs", item: "fresh thyme", prep: "", aisle: "Produce" },
        { amount: 1, unit: "tbsp", item: "cold butter", prep: "", aisle: "Dairy" },
      ],
      steps: [
        { step_num: 1, instruction: "Place seasoned chicken skin-side down in a cold skillet and bring to medium heat for 16 minutes.", duration_sec: 960 },
        { step_num: 2, instruction: "Flip and cook 5 minutes to 170°F; rest chicken and swirl stock, thyme, and cold butter into drippings.", duration_sec: 300 },
      ],
      tags: ["Cast Iron", "Gluten Free"],
      equipment: ["Stainless Skillet"],
      calories: 480,
      protein_g: 38,
      carbs_g: 4,
      fat_g: 33,
      source_type: "editorial",
      source_url: "",
      image_url: getDemoCardSvg("Crispy Herb Chicken", "BISTRO · 32 MIN", "#34d399"),
      notes: "",
      favorite: false,
      rating: 4,
      cook_count: 2,
      created_at: now,
      updated_at: now,
    },
    {
      id: 4,
      title: "Matcha Chia Overnight Oats",
      subtitle: "Grab-and-go morning prep with toasted almonds",
      description: "Creamy ceremonial matcha oat jar prepped in 5 minutes.",
      cuisine: "Breakfast",
      category: "Breakfast",
      servings: 2,
      prep_minutes: 5,
      cook_minutes: 0,
      total_minutes: 5,
      ingredients: [
        { amount: 1, unit: "cup", item: "rolled oats", prep: "", aisle: "Pantry" },
        { amount: 1, unit: "tsp", item: "matcha powder", prep: "", aisle: "Pantry" },
        { amount: 1.5, unit: "cup", item: "oat milk", prep: "", aisle: "Dairy" },
      ],
      steps: [{ step_num: 1, instruction: "Whisk matcha into warm splash of milk, stir in oats and chia seeds, chill overnight.", duration_sec: 120 }],
      tags: ["Meal Prep", "Vegetarian"],
      equipment: ["Mason Jar"],
      calories: 340,
      protein_g: 12,
      carbs_g: 48,
      fat_g: 10,
      source_type: "editorial",
      source_url: "",
      image_url: getDemoCardSvg("Matcha Overnight Oats", "BREAKFAST · 5 MIN", "#2dd4bf"),
      notes: "",
      favorite: false,
      rating: 4,
      cook_count: 1,
      created_at: now,
      updated_at: now,
    },
  ];

  const plan: MealPlanEntryItem[] = [
    { id: 1, plan_date: "", meal_slot: "dinner", recipe_id: 1, custom_title: "Miso Butter Seared Salmon", servings: 2, prep_reminder_time: "", prep_reminder_text: "Pat fillets dry 20 min before cooking", notes: "", status: "active", use_first: true, groceries_synced_at: now, cooked_at: null, created_at: now, updated_at: now, recipe: recipes[0] },
    { id: 2, plan_date: tomorrow, meal_slot: "dinner", recipe_id: 2, custom_title: "Rigatoni alla Vodka with Calabrian Chili", servings: 4, prep_reminder_time: "18:00", prep_reminder_text: "Reserve pasta water", notes: "", status: "active", use_first: false, groceries_synced_at: null, cooked_at: null, created_at: now, updated_at: now, recipe: recipes[1] },
    { id: 3, plan_date: "", meal_slot: "dinner", recipe_id: 3, custom_title: "Crispy Skin Chicken Thighs & Herb Pan Jus", servings: 4, prep_reminder_time: "", prep_reminder_text: "", notes: "", status: "cooked", use_first: false, groceries_synced_at: now, cooked_at: now, created_at: now, updated_at: now, recipe: recipes[2] },
  ];

  const groceries: GroceryItem[] = [
    { id: 1, item_name: "salmon fillets", amount: 2, unit: "fillets", aisle: "Seafood", checked: false, source_recipe_ids: [1], notes: "", created_at: now, updated_at: now },
    { id: 2, item_name: "scallions", amount: 1, unit: "bunch", aisle: "Produce", checked: false, source_recipe_ids: [1], notes: "", created_at: now, updated_at: now },
    { id: 3, item_name: "rigatoni", amount: 1, unit: "lb", aisle: "Pasta & Grains", checked: true, source_recipe_ids: [2], notes: "", created_at: now, updated_at: now },
    { id: 4, item_name: "Calabrian chili paste", amount: 1, unit: "jar", aisle: "Pantry", checked: false, source_recipe_ids: [2], notes: "", created_at: now, updated_at: now },
  ];

  const pantry: PantryItem[] = [
    { id: 1, item_name: "salmon fillets", amount: 2, unit: "fillets", location: "Fridge", aisle: "Seafood", category: "Proteins & Meat", serving_size: "170 g", calories: 354, protein_g: 34.7, carbs_g: 0, fat_g: 22.8, fiber_g: 0, sugar_g: 0, sodium_mg: 99, nutrition_source: "usda", expires_on: tomorrow, days_until_expiry: 1, expiry_status: "soon", notes: "Use tonight", created_at: now, updated_at: now },
    { id: 2, item_name: "white miso paste", amount: 1, unit: "tub", location: "Fridge", aisle: "International", category: "Sauces & Condiments", serving_size: "1 tbsp (18 g)", calories: 35, protein_g: 2.1, carbs_g: 4.8, fat_g: 1.1, fiber_g: 1.0, sugar_g: 1.1, sodium_mg: 670, nutrition_source: "openfoodfacts", expires_on: "2027-03-01", days_until_expiry: 75, expiry_status: "fresh", notes: "", created_at: now, updated_at: now },
    { id: 3, item_name: "parmesan cheese", amount: 8, unit: "oz", location: "Fridge", aisle: "Dairy", category: "Dairy & Eggs", serving_size: "28 g", calories: 120, protein_g: 10.8, carbs_g: 1.1, fat_g: 8.0, fiber_g: 0, sugar_g: 0.2, sodium_mg: 440, nutrition_source: "usda", expires_on: "2027-01-15", days_until_expiry: 30, expiry_status: "fresh", notes: "", created_at: now, updated_at: now },
    { id: 4, item_name: "heavy cream", amount: 1, unit: "pint", location: "Fridge", aisle: "Dairy", category: "Dairy & Eggs", serving_size: "1 tbsp (15 ml)", calories: 51, protein_g: 0.4, carbs_g: 0.4, fat_g: 5.4, fiber_g: 0, sugar_g: 0.4, sodium_mg: 6, nutrition_source: "usda", expires_on: tomorrow, days_until_expiry: 2, expiry_status: "soon", notes: "For vodka sauce", created_at: now, updated_at: now },
  ];

  const guides: ChefGuideItem[] = [
    {
      id: 1,
      slug: "pan-sauce-emulsion",
      title: "Building a Glossy Bistro Pan Sauce Without Splitting",
      track: "Sauces & Heat",
      difficulty: "Beginner",
      read_minutes: 4,
      summary: "How fond, wine reduction, and cold butter work together to coat poultry and fish cleanly.",
      why_it_works: "Cold butter contains water droplets emulsified in milkfat; swirling off heat melts them into a stable glaze.",
      steps: [
        { step_num: 1, title: "Deglaze Over Medium Heat", detail: "Scrape browned fond bits with stock or dry wine until reduced by half.", sensory_cue: "Bubbles thicken slightly." },
        { step_num: 2, title: "Monté au Beurre Off Heat", detail: "Kill the burner and swirl cold cubed butter one piece at a time." },
      ],
      mistakes: [{ mistake: "Boiling after butter goes in", fix: "Always drop to low or off-heat before mounting butter." }],
      keywords: ["sauce", "butter", "pan"],
      video_url: "",
      video_title: "",
      favorite: true,
      is_custom: false,
      created_at: now,
      updated_at: now,
    },
  ];

  return {
    recipes,
    plan,
    groceries,
    pantry,
    collections: [
      { id: 1, name: "Weeknight 30-Min Favorites", description: "Fast reliable dinners", color: "#f59e0b", recipe_count: 2, created_at: now },
    ],
    guides,
    schoolChannels: [
      { id: "UCdemoChef1", channel_id: "UCdemoChef1", name: "Test Kitchen Techniques (Demo)", handle: "@testkitchen", style: "Technique & Science", description: "Sauce emulsions, knife work, and heat control.", added_at: now } as unknown as ChefYouTubeChannel,
      { id: "UCdemoChef2", channel_id: "UCdemoChef2", name: "Weeknight Pantry Studio (Demo)", handle: "@weeknightpantry", style: "Modern Weeknight", description: "30-minute cast iron and pasta riffs.", added_at: now } as unknown as ChefYouTubeChannel,
    ].map(({ channel_id, name, handle, style, description, added_at }) => ({ channel_id, name, handle, style, description, added_at })),
    savedVideoIds: ["demo-v1"],
    settings: {
      default_servings: 2,
      dietary_notes: "High protein, Mediterranean & Asian weeknights",
      equipment: ["Cast Iron Skillet", "Dutch Oven", "Chef Knife", "Instant-Read Thermometer"],
      pantry_staples: ["Olive oil", "Kosher salt", "Black pepper", "Garlic", "Butter"],
      quick_add_ingredients: ["salmon", "chicken thighs", "pasta", "eggs", "spinach", "parmesan"],
    },
  };
}

function getChefState(): ChefDemoState {
  return loadSlice("chef", buildInitialChefState);
}

function saveChefState(st: ChefDemoState): void {
  saveSlice("chef", st);
}

export function handleChefDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/chef/")) return undefined;

  const st = getChefState();

  if (path === "/api/chef/overview") {
    const activePlan = st.plan.filter((p) => (p.status ?? "active") === "active");
    return {
      recipe_count: st.recipes.length,
      favorite_count: st.recipes.filter((r) => r.favorite).length,
      planned_this_week_count: activePlan.length,
      unchecked_grocery_count: st.groceries.filter((g) => !g.checked).length,
      pantry_count: st.pantry.length,
      expiring_soon_count: st.pantry.filter((p) => p.expiry_status === "soon").length,
      settings: st.settings,
      tonight_meals: activePlan,
      recent_recipes: st.recipes.slice(0, 4),
    } as ChefOverview;
  }

  if (path === "/api/chef/settings") {
    if (method === "PUT") {
      st.settings = { ...st.settings, ...(body as Partial<ChefSettings>) };
      saveChefState(st);
    }
    return st.settings;
  }

  if (path === "/api/chef/recipes" && method === "GET") {
    const q = (query.get("q") || "").toLowerCase();
    const fav = query.get("favorite") === "true" || query.get("favorite_only") === "true";
    const category = query.get("category");
    const cuisine = query.get("cuisine");
    const maxMin = query.get("max_minutes") ? Number(query.get("max_minutes")) : null;
    const maxCal = query.get("max_calories") ? Number(query.get("max_calories")) : null;
    const minProt = query.get("min_protein") ? Number(query.get("min_protein")) : null;
    const pantryReady = query.get("pantry_ready") === "true";
    const maxMissing = query.get("max_missing") != null ? Number(query.get("max_missing")) : 2;
    const list = st.recipes.filter((r) => {
      if (fav && !r.favorite) return false;
      if (category && category !== "all" && r.category !== category) return false;
      if (cuisine && cuisine !== "all" && !r.cuisine.toLowerCase().includes(cuisine.toLowerCase())) return false;
      if (maxMin && r.total_minutes > maxMin) return false;
      if (maxCal && (r.calories ?? 0) > maxCal) return false;
      if (minProt && (r.protein_g ?? 0) < minProt) return false;
      if (q && !r.title.toLowerCase().includes(q) && !r.cuisine.toLowerCase().includes(q)) return false;
      return true;
    });
    if (pantryReady) {
      const staples = (st.settings.pantry_staples || []).map((s) => s.toLowerCase());
      const cooking = st.pantry.filter((p) => p.is_cooking_ingredient !== false);
      return list
        .map((r) => {
          const req = r.ingredients.filter((i) => !i.optional);
          let have = 0;
          for (const ing of req) {
            const low = ing.item.toLowerCase();
            if (
              cooking.some((p) => {
                const c = (p.canonical_ingredient || p.item_name).toLowerCase();
                return c && (low.includes(c) || c.includes(low));
              }) ||
              staples.some((s) => s && low.includes(s))
            ) {
              have += 1;
            }
          }
          const missing = Math.max(0, req.length - have);
          const pct = req.length > 0 ? Math.round((have / req.length) * 100) : 0;
          return { ...r, pantry_match_pct: pct, pantry_missing_count: missing };
        })
        .filter((r) => (r.pantry_missing_count ?? 0) <= maxMissing)
        .sort((a, b) => (a.pantry_missing_count ?? 99) - (b.pantry_missing_count ?? 99));
    }
    return list;
  }

  if (path === "/api/chef/recipes" && method === "POST") {
    const d = body as RecipeDraft;
    const created: RecipeItem = {
      id: nextNumericId(st.recipes, 10),
      title: d.title || "Untitled Dish",
      subtitle: d.subtitle || "",
      description: d.description || "",
      cuisine: d.cuisine || "American",
      category: d.category || "Dinner",
      servings: d.servings || 2,
      prep_minutes: d.prep_minutes || 10,
      cook_minutes: d.cook_minutes || 20,
      total_minutes: (d.prep_minutes || 10) + (d.cook_minutes || 20),
      ingredients: d.ingredients || [],
      steps: d.steps || [],
      tags: d.tags || [],
      equipment: d.equipment || [],
      calories: d.calories ?? 480,
      protein_g: d.protein_g ?? 28,
      carbs_g: d.carbs_g ?? 35,
      fat_g: d.fat_g ?? 18,
      source_type: d.source_type || "manual",
      source_url: d.source_url || "",
      image_url: d.image_url || getDemoCardSvg(d.title || "Custom Recipe", "VAULT", "#f59e0b"),
      notes: d.notes || "",
      favorite: Boolean(d.favorite),
      rating: d.rating ?? null,
      cook_count: 0,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.recipes.unshift(created);
    saveChefState(st);
    return created;
  }

  const cookDeductMatch = path.match(/^\/api\/chef\/recipes\/(\d+)\/(?:cook|logs|cook-deduct)$/);
  if (cookDeductMatch && method === "POST") {
    const rid = Number(cookDeductMatch[1]);
    const r = st.recipes.find((x) => x.id === rid);
    const ts = nowIso();
    if (r) {
      r.cook_count += 1;
      r.last_cooked_at = ts;
      for (const p of st.plan) {
        if (p.recipe_id === rid && (p.status ?? "active") === "active") {
          p.status = "cooked";
          p.cooked_at = ts;
          p.updated_at = ts;
        }
      }
      saveChefState(st);
      if (path.endsWith("/logs")) {
        return { id: Date.now(), recipe_id: rid, cooked_at: ts, rating: (body as { rating?: number })?.rating ?? null, notes: (body as { notes?: string })?.notes ?? "", tweaks: (body as { tweaks?: string })?.tweaks ?? "", photo_url: "" };
      }
      if (path.endsWith("/cook-deduct")) {
        return { recipe_id: rid, recipe_title: r.title, servings: r.servings, matched_count: 1, updated_items: [], removed_items: [], unmatched_count: 0, cook_log_id: 1, remaining_pantry_count: st.pantry.length };
      }
      return r;
    }
  }

  const favMatch = path.match(/^\/api\/chef\/recipes\/(\d+)\/favorite$/);
  if (favMatch && method === "POST") {
    const rid = Number(favMatch[1]);
    const r = st.recipes.find((x) => x.id === rid) ?? st.recipes[0];
    if (r) {
      r.favorite = !r.favorite;
      r.updated_at = nowIso();
      saveChefState(st);
    }
    return r;
  }

  const colMatch = path.match(/^\/api\/chef\/recipes\/(\d+)\/collections$/);
  if (colMatch) {
    return { collection_ids: [1] };
  }

  const similarMatch = path.match(/^\/api\/chef\/recipes\/(\d+)\/similar$/);
  if (similarMatch && method === "GET") {
    const rid = Number(similarMatch[1]);
    const limit = Math.max(1, Math.min(24, Number(query.get("limit") || 8)));
    const source = st.recipes.find((x) => x.id === rid) ?? st.recipes[0];
    if (!source) return { source_recipe_id: rid, source_title: "", similar: [] } as SimilarRecipesResponse;
    const srcCuisine = (source.cuisine || "").toLowerCase();
    const srcIngs = new Set(
      source.ingredients.map((i) => i.item.toLowerCase().trim()).filter(Boolean)
    );
    const staples = (st.settings.pantry_staples || []).map((s) => s.toLowerCase());
    const cooking = st.pantry.filter((p) => p.is_cooking_ingredient !== false);
    const similar = st.recipes
      .filter((r) => r.id !== source.id)
      .map((r) => {
        const shared = r.ingredients
          .map((i) => i.item.toLowerCase().trim())
          .filter((nm) => srcIngs.has(nm));
        const sameCuisine = Boolean(srcCuisine && r.cuisine.toLowerCase() === srcCuisine);
        const sameCategory = r.category === source.category;
        const req = r.ingredients.filter((i) => !i.optional);
        let have = 0;
        const missing: string[] = [];
        for (const ing of req) {
          const low = ing.item.toLowerCase();
          if (
            cooking.some((p) => {
              const c = (p.canonical_ingredient || p.item_name).toLowerCase();
              return c && (low.includes(c) || c.includes(low));
            }) ||
            staples.some((s) => s && low.includes(s))
          ) {
            have += 1;
          } else {
            missing.push(ing.item);
          }
        }
        const matchPct = req.length > 0 ? Math.round((have / req.length) * 100) : 0;
        const parts: string[] = [];
        if (sameCuisine && r.cuisine) parts.push(r.cuisine);
        if (shared.length > 0) parts.push(`shares ${shared.slice(0, 3).join(", ")}`);
        else if (sameCategory) parts.push(`${r.category} pairing`);
        return {
          recipe: r,
          similarity_score: shared.length * 3 + (sameCuisine ? 3.5 : 0) + (sameCategory ? 2 : 0),
          shared_ingredients: shared.slice(0, 4),
          reason: parts.join(" · ") || "Similar flavor profile",
          match_pct: matchPct,
          missing_count: missing.length,
          missing_ingredients: missing.slice(0, 6),
        };
      })
      .sort((a, b) => b.similarity_score - a.similarity_score)
      .slice(0, limit);
    return {
      source_recipe_id: source.id,
      source_title: source.title,
      similar,
    } as SimilarRecipesResponse;
  }

  const pantryCheckMatch = path.match(/^\/api\/chef\/recipes\/(\d+)\/pantry-check$/);
  if (pantryCheckMatch && method === "GET") {
    const rid = Number(pantryCheckMatch[1]);
    const rec = st.recipes.find((x) => x.id === rid) ?? st.recipes[0];
    const includeStaples = query.get("include_staples") !== "false";
    const staples = includeStaples ? (st.settings.pantry_staples || []).map((s) => s.toLowerCase()) : [];
    const cooking = st.pantry.filter((p) => p.is_cooking_ingredient !== false);
    const pantryMatched: string[] = [];
    const stapleMatched: string[] = [];
    const expiringMatched: string[] = [];
    const missingIngredients: string[] = [];
    let haveReq = 0;
    let totalReq = 0;
    const ingredients = (rec?.ingredients || []).map((ing) => {
      const low = ing.item.toLowerCase();
      const pHit = cooking.find((p) => {
        const c = (p.canonical_ingredient || p.item_name).toLowerCase();
        return c && (low.includes(c) || c.includes(low));
      });
      const sHit = !pHit ? staples.find((s) => s && low.includes(s)) : undefined;
      const status = pHit ? "pantry" : sHit ? "staple" : "missing";
      if (!ing.optional) {
        totalReq += 1;
        if (status !== "missing") haveReq += 1;
        else missingIngredients.push(ing.item);
      }
      if (status === "pantry" && pHit) {
        pantryMatched.push(ing.item);
        if ((pHit.expiry_status === "soon" || pHit.expiry_status === "expired") && !expiringMatched.includes(pHit.item_name)) {
          expiringMatched.push(pHit.item_name);
        }
      } else if (status === "staple") {
        stapleMatched.push(ing.item);
      }
      return {
        item: ing.item,
        optional: Boolean(ing.optional),
        status,
        matched_pantry_id: pHit ? pHit.id : null,
        matched_item_name: pHit ? pHit.item_name : sHit || "",
        matched_canonical: pHit ? pHit.canonical_ingredient || pHit.item_name : sHit || "",
        matched_location: pHit ? pHit.location : status === "staple" ? "Staple" : "",
        expiry_status: pHit ? pHit.expiry_status : "none",
      };
    });
    const missingCount = Math.max(0, totalReq - haveReq);
    return {
      recipe_id: rec?.id ?? rid,
      total_required: totalReq,
      have_count: haveReq,
      missing_count: missingCount,
      match_pct: totalReq > 0 ? Math.round((haveReq / totalReq) * 100) : 0,
      pantry_matched: pantryMatched,
      staple_matched: stapleMatched,
      expiring_matched: expiringMatched,
      missing_ingredients: missingIngredients,
      ingredients,
    };
  }

  const recMatch = path.match(/^\/api\/chef\/recipes\/(\d+)$/);
  if (recMatch) {
    const rid = Number(recMatch[1]);
    if (method === "DELETE") {
      st.recipes = st.recipes.filter((x) => x.id !== rid);
      saveChefState(st);
      return { deleted: true };
    }
    const r = st.recipes.find((x) => x.id === rid) ?? st.recipes[0];
    if (method === "PUT" || method === "PATCH") {
      Object.assign(r, body as Partial<RecipeItem>, { updated_at: nowIso() });
      saveChefState(st);
    }
    return r;
  }

  if (path === "/api/chef/library/stats") {
    return {
      total_recipes: st.recipes.length,
      cookbook_count: st.recipes.length,
      library_count: st.recipes.length,
      with_calories_count: st.recipes.length,
      with_image_count: st.recipes.length,
      indexed_fts_count: st.recipes.length,
      indexed_ingredient_rows: 18,
      editorial_count: st.recipes.length,
      top_cuisines: [{ value: "Italian", count: 1 }, { value: "Japanese-American", count: 1 }],
      top_sources: [{ value: "editorial", count: st.recipes.length }],
      categories: [{ value: "Dinner", count: 3 }, { value: "Breakfast", count: 1 }],
    } as ChefLibraryStats;
  }

  if (path === "/api/chef/discover") {
    return {
      shelves: [
        { id: "fast", title: "30-Minute Weeknight Picks", subtitle: "Minimal prep, high flavor", recipes: st.recipes.slice(0, 3) },
      ],
    } as DiscoveryResponse;
  }

  if (path === "/api/chef/discover/roulette") {
    const picked = st.recipes[Math.floor(Math.random() * st.recipes.length)] ?? st.recipes[0];
    return { recipes: picked ? [picked] : [] };
  }

  if (path === "/api/chef/tonight") {
    const req = (body || {}) as {
      ingredients?: string[];
      use_pantry?: boolean;
      include_staples?: boolean;
      max_missing?: number | null;
      prioritize_expiring?: boolean;
      dinners_only?: boolean;
      shuffle?: boolean;
    };
    const usePantry = req.use_pantry !== false;
    const includeStaples = req.include_staples !== false;
    const userIngs = (req.ingredients || []).map((x) => x.trim().toLowerCase()).filter(Boolean);
    const staples = includeStaples ? (st.settings.pantry_staples || []).map((s) => s.toLowerCase()) : [];
    const cooking = usePantry ? st.pantry.filter((p) => p.is_cooking_ingredient !== false) : [];
    const baseRecipes = req.dinners_only !== false ? st.recipes.filter((r) => r.category === "Dinner") : st.recipes;
    let vaultMatches = baseRecipes
      .map((recipe) => {
        const matched: string[] = [];
        const pMatched: string[] = [];
        const sMatched: string[] = [];
        const eMatched: string[] = [];
        const missing: string[] = [];
        for (const ing of recipe.ingredients) {
          if (ing.optional) continue;
          const low = ing.item.toLowerCase();
          if (userIngs.some((u) => low.includes(u) || u.includes(low))) {
            matched.push(ing.item);
            continue;
          }
          const pHit = cooking.find((p) => {
            const c = (p.canonical_ingredient || p.item_name).toLowerCase();
            return c && (low.includes(c) || c.includes(low));
          });
          if (pHit) {
            pMatched.push(ing.item);
            if ((pHit.expiry_status === "soon" || pHit.expiry_status === "expired") && !eMatched.includes(pHit.item_name)) {
              eMatched.push(pHit.item_name);
            }
            continue;
          }
          if (staples.some((s) => s && low.includes(s))) {
            sMatched.push(ing.item);
            continue;
          }
          missing.push(ing.item);
        }
        const total = Math.max(1, matched.length + pMatched.length + sMatched.length + missing.length);
        const pct = Math.round(((matched.length + pMatched.length + sMatched.length) / total) * 100);
        return {
          recipe,
          match_pct: pct,
          matched_count: matched.length,
          matched_ingredients: matched,
          pantry_matched: pMatched,
          staple_matched: sMatched,
          expiring_matched: eMatched,
          missing_ingredients: missing,
          missing_count: missing.length,
        };
      })
      .filter((m) => (req.max_missing != null ? (m.missing_count ?? 0) <= req.max_missing : true))
      .sort((a, b) => (a.missing_count ?? 99) - (b.missing_count ?? 99));
    if (req.shuffle) {
      vaultMatches = [...vaultMatches].sort(() => Math.random() - 0.5);
    }
    return {
      vault_matches: vaultMatches.slice(0, 8),
      searched_count: st.recipes.length,
      pantry_used: usePantry,
      ai_suggestions: [
        { title: "Miso Glazed Salmon Rice Bowl", tagline: "Uses salmon & scallions expiring soon in fridge", cuisine: "Japanese-American", est_minutes: 20, est_calories: 520, gear_used: ["Cast Iron Skillet"], missing_ingredients: [], why_it_works: "Clears your most urgent fridge protein cleanly." },
      ],
      model_used: "credenza-demo",
    } as TonightMatchResponse;
  }

  if (path === "/api/chef/meal-plan/zero-waste") {
    return {
      entries: st.plan,
      shared_perishables: [{ ingredient: "scallions", count: 2, recipe_titles: ["Miso Butter Seared Salmon", "Rigatoni alla Vodka"] }],
      estimated_unique_groceries: 6,
      savings_summary: "Overlap two fresh perishables across 3 dinners.",
    } as ZeroWastePlanResponse;
  }

  if (path === "/api/chef/meal-plan/autofill" && method === "POST") {
    return { entries: st.plan, model_used: "credenza-demo" };
  }

  if (path === "/api/chef/meal-plan/to-groceries" && method === "POST") {
    return { recipes_processed: st.plan.length, ingredients_added: 0, items: st.groceries };
  }

  if (path === "/api/chef/hopper" && method === "GET") {
    const active = st.plan
      .filter((e) => (e.status ?? "active") === "active")
      .slice()
      .sort((a, b) => {
        const ufDiff = (b.use_first ? 1 : 0) - (a.use_first ? 1 : 0);
        if (ufDiff !== 0) return ufDiff;
        const pinA = a.plan_date ? 0 : 1;
        const pinB = b.plan_date ? 0 : 1;
        if (pinA !== pinB) return pinA - pinB;
        if (a.plan_date !== b.plan_date) return a.plan_date.localeCompare(b.plan_date);
        return b.id - a.id;
      });
    const cooked_recent = st.plan
      .filter((e) => e.status === "cooked")
      .slice()
      .sort((a, b) => (b.cooked_at || b.updated_at).localeCompare(a.cooked_at || a.updated_at))
      .slice(0, 12);
    const activeRids = new Set(active.map((a) => a.recipe_id).filter((x): x is number => x != null));
    const rotation = st.recipes
      .filter((r) => (r.favorite || r.cook_count > 0) && !activeRids.has(r.id))
      .slice(0, 12);
    const unsynced_count = active.filter((e) => e.recipe_id != null && !e.groceries_synced_at).length;
    const pinned_count = active.filter((e) => Boolean(e.plan_date)).length;
    return { active, cooked_recent, rotation, unsynced_count, pinned_count } as DinnerHopperResponse;
  }

  const hopperCookedMatch = path.match(/^\/api\/chef\/hopper\/(\d+)\/cooked$/);
  if (hopperCookedMatch && method === "POST") {
    const id = Number(hopperCookedMatch[1]);
    const found = st.plan.find((e) => e.id === id);
    if (found) {
      const ts = nowIso();
      found.status = "cooked";
      found.cooked_at = ts;
      found.updated_at = ts;
      if (found.recipe_id != null) {
        const rec = st.recipes.find((r) => r.id === found.recipe_id);
        if (rec) {
          rec.cook_count += 1;
          rec.last_cooked_at = ts;
        }
      }
      saveChefState(st);
      return found;
    }
  }

  const hopperReaddMatch = path.match(/^\/api\/chef\/hopper\/(\d+)\/readd$/);
  if (hopperReaddMatch && method === "POST") {
    const id = Number(hopperReaddMatch[1]);
    const src = st.plan.find((e) => e.id === id);
    if (src) {
      const ts = nowIso();
      const rec = src.recipe_id ? st.recipes.find((r) => r.id === src.recipe_id) ?? null : null;
      const entry: MealPlanEntryItem = {
        id: nextNumericId(st.plan, 1),
        plan_date: "",
        meal_slot: src.meal_slot || "dinner",
        recipe_id: rec?.id ?? src.recipe_id ?? null,
        custom_title: src.custom_title || rec?.title || "Dinner",
        servings: src.servings || rec?.servings || 4,
        prep_reminder_time: "",
        prep_reminder_text: "",
        notes: src.notes || "",
        status: "active",
        use_first: false,
        groceries_synced_at: null,
        cooked_at: null,
        created_at: ts,
        updated_at: ts,
        recipe: rec,
      };
      st.plan.unshift(entry);
      saveChefState(st);
      return entry;
    }
  }

  if (path === "/api/chef/hopper/to-groceries" && method === "POST") {
    const p = (body as { entry_ids?: number[]; force_all?: boolean; clear_checked_first?: boolean }) || {};
    if (p.clear_checked_first) {
      st.groceries = st.groceries.filter((g) => !g.checked);
    }
    const active = st.plan.filter((e) => (e.status ?? "active") === "active");
    let skipped_already_synced = 0;
    const candidates = p.entry_ids?.length
      ? active.filter((e) => p.entry_ids!.includes(e.id))
      : p.force_all
      ? active
      : active.filter((e) => {
          if (e.groceries_synced_at) {
            if (e.recipe_id != null) skipped_already_synced += 1;
            return false;
          }
          return true;
        });

    const ts = nowIso();
    let recipes_processed = 0;
    let entries_synced = 0;
    let skipped_custom = 0;
    let ingredients_added = 0;
    for (const ent of candidates) {
      const rec = ent.recipe_id ? st.recipes.find((r) => r.id === ent.recipe_id) : undefined;
      if (!rec) {
        skipped_custom += 1;
        continue;
      }
      for (const ing of rec.ingredients) {
        if (!st.groceries.some((g) => !g.checked && g.item_name.toLowerCase() === ing.item.toLowerCase())) {
          st.groceries.push({
            id: nextNumericId(st.groceries, 1),
            item_name: ing.item,
            amount: ing.amount ?? 1,
            unit: ing.unit || "",
            aisle: ing.aisle || "Pantry",
            checked: false,
            source_recipe_ids: [rec.id],
            notes: "",
            created_at: ts,
            updated_at: ts,
          });
        }
        ingredients_added += 1;
      }
      ent.groceries_synced_at = ts;
      ent.updated_at = ts;
      recipes_processed += 1;
      entries_synced += 1;
    }
    saveChefState(st);
    return {
      recipes_processed,
      entries_synced,
      skipped_already_synced,
      skipped_custom,
      ingredients_added,
      items: st.groceries,
    };
  }

  if (path === "/api/chef/hopper/send-telegram" && method === "POST") {
    const active = st.plan.filter((e) => (e.status ?? "active") === "active");
    const lines = active.map((e) => `${e.use_first ? "🔥 " : "• "}${e.recipe?.title || e.custom_title}`);
    return {
      ok: true,
      message: `🍽️ Tonight's Dinner Hopper (${active.length} stocked)\n\n${lines.join("\n")}`,
    };
  }

  if (path === "/api/chef/meal-plan") {
    if (method === "POST") {
      const p = body as { plan_date?: string; meal_slot?: string; recipe_id?: number; custom_title?: string; servings?: number; use_first?: boolean; prep_reminder_time?: string; prep_reminder_text?: string; notes?: string };
      const rec = st.recipes.find((r) => r.id === p.recipe_id);
      const ts = nowIso();
      const entry: MealPlanEntryItem = {
        id: nextNumericId(st.plan, 1),
        plan_date: p.plan_date ?? "",
        meal_slot: p.meal_slot || "dinner",
        recipe_id: rec?.id ?? null,
        custom_title: p.custom_title || rec?.title || "Dinner",
        servings: p.servings || rec?.servings || 4,
        prep_reminder_time: p.prep_reminder_time || "",
        prep_reminder_text: p.prep_reminder_text || "",
        notes: p.notes || "",
        status: "active",
        use_first: Boolean(p.use_first),
        groceries_synced_at: null,
        cooked_at: null,
        created_at: ts,
        updated_at: ts,
        recipe: rec || null,
      };
      st.plan.push(entry);
      saveChefState(st);
      return entry;
    }
    return st.plan;
  }
  const mpDel = path.match(/^\/api\/chef\/meal-plan\/(\d+)$/);
  if (mpDel) {
    const id = Number(mpDel[1]);
    if (method === "DELETE") {
      st.plan = st.plan.filter((e) => e.id !== id);
      saveChefState(st);
      return { deleted: id };
    }
    const found = st.plan.find((e) => e.id === id) ?? st.plan[0];
    if (found && (method === "PUT" || method === "PATCH")) {
      Object.assign(found, body as Partial<MealPlanEntryItem>, { updated_at: nowIso() });
      saveChefState(st);
    }
    return found;
  }

  if (path === "/api/chef/groceries") {
    if (method === "POST") {
      const p = body as { item_name: string; amount?: number; unit?: string; aisle?: string };
      const item: GroceryItem = { id: nextNumericId(st.groceries, 1), item_name: p.item_name, amount: p.amount ?? 1, unit: p.unit || "", aisle: p.aisle || "Pantry", checked: false, source_recipe_ids: [], notes: "", created_at: nowIso(), updated_at: nowIso() };
      st.groceries.unshift(item);
      saveChefState(st);
      return item;
    }
    return st.groceries;
  }
  if (path === "/api/chef/groceries/clear-checked" && method === "POST") {
    const before = st.groceries.length;
    st.groceries = st.groceries.filter((g) => !g.checked);
    saveChefState(st);
    return { removed: before - st.groceries.length, items: st.groceries };
  }
  if (path === "/api/chef/groceries/move-to-pantry" && method === "POST") {
    const checked = st.groceries.filter((g) => g.checked);
    for (const g of checked) {
      st.pantry.unshift({
        id: nextNumericId(st.pantry, 1),
        item_name: g.item_name,
        amount: g.amount ?? 1,
        unit: g.unit || "",
        location: "Pantry",
        aisle: g.aisle || "Pantry",
        expires_on: "",
        days_until_expiry: 14,
        expiry_status: "fresh",
        notes: g.notes || "",
        created_at: nowIso(),
        updated_at: nowIso(),
      });
    }
    st.groceries = st.groceries.filter((g) => !g.checked);
    saveChefState(st);
    return { moved_count: checked.length, pantry_items: st.pantry, grocery_items: st.groceries };
  }
  const grocFromRec = path.match(/^\/api\/chef\/groceries\/from-recipe\/(\d+)$/);
  if (grocFromRec && method === "POST") {
    const rid = Number(grocFromRec[1]);
    const rec = st.recipes.find((r) => r.id === rid) ?? st.recipes[0];
    const missingOnly = Boolean((body as { missing_only?: boolean })?.missing_only);
    const staples = (st.settings.pantry_staples || []).map((s) => s.toLowerCase());
    const cooking = st.pantry.filter((p) => p.is_cooking_ingredient !== false);
    let added = 0;
    let skippedPantry = 0;
    if (rec) {
      for (const ing of rec.ingredients) {
        if (missingOnly) {
          const low = ing.item.toLowerCase();
          const owned =
            cooking.some((p) => {
              const c = (p.canonical_ingredient || p.item_name).toLowerCase();
              return c && (low.includes(c) || c.includes(low));
            }) || staples.some((s) => s && low.includes(s));
          if (owned) {
            skippedPantry += 1;
            continue;
          }
        }
        if (!st.groceries.some((g) => g.item_name.toLowerCase() === ing.item.toLowerCase())) {
          st.groceries.push({
            id: nextNumericId(st.groceries, 1),
            item_name: ing.item,
            amount: ing.amount ?? 1,
            unit: ing.unit || "",
            aisle: ing.aisle || "Pantry",
            checked: false,
            source_recipe_ids: [rec.id],
            notes: "",
            created_at: nowIso(),
            updated_at: nowIso(),
          });
          added += 1;
        }
      }
      saveChefState(st);
    }
    return { added_count: added, skipped_pantry_count: skippedPantry, items: st.groceries };
  }
  const grocMatch = path.match(/^\/api\/chef\/groceries\/(\d+)$/);
  if (grocMatch) {
    const id = Number(grocMatch[1]);
    if (method === "DELETE") {
      st.groceries = st.groceries.filter((g) => g.id !== id);
      saveChefState(st);
      return { deleted: id };
    }
    const g = st.groceries.find((x) => x.id === id);
    if (g && (method === "PUT" || method === "PATCH")) {
      Object.assign(g, body as Partial<GroceryItem>, { updated_at: nowIso() });
      saveChefState(st);
      return g;
    }
  }

  if (path === "/api/chef/pantry/barcode/stock" && method === "POST") {
    const p = body as Partial<PantryItem> & { barcode?: string };
    const ts = nowIso();
    const existing = st.pantry.find(
      (x) =>
        x.item_name.toLowerCase() === (p.item_name || "").trim().toLowerCase() &&
        x.location.toLowerCase() === (p.location || "Pantry").trim().toLowerCase()
    );
    if (existing) {
      existing.amount = Number(existing.amount ?? 0) + Number(p.amount ?? 1);
      existing.updated_at = ts;
      saveChefState(st);
      return { pantry_item: existing, cached: true };
    }
    const item: PantryItem = {
      id: nextNumericId(st.pantry, 1),
      item_name: p.item_name || "Scanned Item",
      amount: p.amount ?? 1,
      unit: p.unit || "",
      location: p.location || "Pantry",
      aisle: p.aisle || "Pantry & Dry Goods",
      expires_on: p.expires_on || "",
      days_until_expiry: p.expires_on ? 14 : null,
      expiry_status: p.expires_on ? "fresh" : "none",
      notes: p.notes || (p.barcode ? `UPC ${p.barcode}` : ""),
      created_at: ts,
      updated_at: ts,
    };
    st.pantry.unshift(item);
    saveChefState(st);
    return { pantry_item: item, cached: true };
  }

  if (path === "/api/chef/pantry/barcode/scan-photo" && method === "POST") {
    return {
      found: true,
      cached: false,
      barcode: "0041196010121",
      item_name: "Progresso Minestrone",
      brand: "Progresso",
      amount: 19,
      unit: "oz",
      aisle: "Pantry & Dry Goods",
      location: "Pantry",
      image_url: "",
      source: "credenza-demo",
      model_used: "credenza-demo",
    } as BarcodeLookupResult;
  }

  const barcodeLookupMatch = path.match(/^\/api\/chef\/pantry\/barcode\/([^/]+)$/);
  if (barcodeLookupMatch && method === "GET") {
    const raw = decodeURIComponent(barcodeLookupMatch[1]).replace(/\D+/g, "");
    const demoCatalog: Record<string, Partial<BarcodeLookupResult>> = {
      "0041196010121": { item_name: "Progresso Minestrone", brand: "Progresso", amount: 19, unit: "oz", aisle: "Pantry & Dry Goods", location: "Pantry" },
      "0038000138416": { item_name: "Pringles Original", brand: "Pringles", amount: 5.5, unit: "oz", aisle: "Pantry & Dry Goods", location: "Pantry" },
      "0011110838025": { item_name: "Kroger Whole Milk", brand: "Kroger", amount: 1, unit: "gal", aisle: "Dairy & Eggs", location: "Fridge" },
    };
    const hit = demoCatalog[raw];
    if (hit) {
      return {
        found: true,
        cached: false,
        barcode: raw,
        item_name: hit.item_name || "Demo Grocery Item",
        brand: hit.brand || "",
        amount: hit.amount ?? 1,
        unit: hit.unit || "",
        aisle: hit.aisle || "Pantry & Dry Goods",
        location: hit.location || "Pantry",
        image_url: "",
        source: "credenza-demo",
      } as BarcodeLookupResult;
    }
    return {
      found: true,
      cached: false,
      barcode: raw || "000000000000",
      item_name: `Scanned Pantry Item (${raw.slice(-4) || "Demo"})`,
      brand: "Credenza Demo",
      amount: 1,
      unit: "pack",
      aisle: "Pantry & Dry Goods",
      location: "Pantry",
      image_url: "",
      source: "credenza-demo",
    } as BarcodeLookupResult;
  }

  if (path === "/api/chef/pantry/normalize" && method === "POST") {
    for (const p of st.pantry) {
      if (!p.canonical_ingredient) p.canonical_ingredient = p.item_name.toLowerCase();
      if (p.is_cooking_ingredient == null) p.is_cooking_ingredient = true;
    }
    saveChefState(st);
    const cookingCount = st.pantry.filter((p) => p.is_cooking_ingredient !== false).length;
    return {
      processed: st.pantry.length,
      updated: 0,
      cooking_count: cookingCount,
      excluded_count: st.pantry.length - cookingCount,
      items: st.pantry,
    };
  }

  if (path === "/api/chef/pantry/nutrition/backfill" && method === "POST") {
    return { processed: 0, updated: 0, skipped: 0, items: [] };
  }

  const pNutMatch = path.match(/^\/api\/chef\/pantry\/(\d+)\/nutrition\/refresh$/);
  if (pNutMatch && method === "POST") {
    const id = Number(pNutMatch[1]);
    const found = st.pantry.find((x) => x.id === id);
    if (found) {
      found.serving_size = found.serving_size || "100 g";
      found.calories = found.calories ?? 140;
      found.protein_g = found.protein_g ?? 6;
      found.carbs_g = found.carbs_g ?? 18;
      found.fat_g = found.fat_g ?? 5;
      found.nutrition_source = "credenza-demo";
      found.updated_at = nowIso();
      saveChefState(st);
      return found;
    }
  }

  if (path === "/api/chef/pantry") {
    if (method === "POST") {
      const p = body as Partial<PantryItem>;
      const item: PantryItem = {
        id: nextNumericId(st.pantry, 1),
        item_name: p.item_name || "Item",
        amount: p.amount ?? 1,
        unit: p.unit || "",
        location: p.location || "Fridge",
        aisle: p.aisle || "Pantry",
        category: p.category || "Other",
        serving_size: p.serving_size || "100 g",
        calories: p.calories ?? 120,
        protein_g: p.protein_g ?? 5,
        carbs_g: p.carbs_g ?? 15,
        fat_g: p.fat_g ?? 4,
        fiber_g: p.fiber_g ?? 2,
        sugar_g: p.sugar_g ?? 3,
        sodium_mg: p.sodium_mg ?? 180,
        nutrition_source: p.nutrition_source || "credenza-demo",
        canonical_ingredient: p.canonical_ingredient || (p.item_name || "item").toLowerCase(),
        is_cooking_ingredient: p.is_cooking_ingredient !== false,
        expires_on: p.expires_on || "",
        days_until_expiry: 14,
        expiry_status: "fresh",
        notes: p.notes || "",
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.pantry.unshift(item);
      saveChefState(st);
      return item;
    }
    return st.pantry;
  }
  const panMatch = path.match(/^\/api\/chef\/pantry\/(\d+)$/);
  if (panMatch) {
    const id = Number(panMatch[1]);
    if (method === "DELETE") {
      st.pantry = st.pantry.filter((x) => x.id !== id);
      saveChefState(st);
      return { deleted: id };
    }
    const p = st.pantry.find((x) => x.id === id);
    if (p && (method === "PUT" || method === "PATCH")) {
      Object.assign(p, body as Partial<PantryItem>, { updated_at: nowIso() });
      saveChefState(st);
      return p;
    }
  }

  if (path === "/api/chef/collections") return st.collections;
  if (path === "/api/chef/school/reference") {
    return {
      temperatures: [
        { item: "Salmon Fillet (Medium)", target_f: "125°F", pull_f: "120°F", notes: "Carryover warms center while resting." },
        { item: "Chicken Thighs", target_f: "175°F", pull_f: "170°F", notes: "Breaks down connective tissue for juicy meat." },
      ],
      substitutions: [
        { missing: "Buttermilk", substitute: "Whole milk + lemon juice", ratio: "1 cup + 1 tbsp", best_for: "Pancakes & marinades" },
      ],
      ratios: [
        { name: "Classic Vinaigrette", ratio: "3 : 1", example: "3 tbsp olive oil : 1 tbsp vinegar", notes: "Add 1 tsp Dijon mustard to bind." },
      ],
      conversions: [
        { measure: "1 tbsp butter", equivalent: "3 tsp", grams: "14 g", note: "1/8 stick" },
      ],
      rescues: [
        { problem: "Broken pan sauce", diagnosis: "Heat too high after adding butter", immediate_fix: "Kill flame and whisk in 1 tbsp ice-cold water." },
      ],
    } as ChefReferenceData;
  }
  if (path === "/api/chef/school/guides") {
    if (method === "POST") {
      const p = body as Partial<ChefGuideItem>;
      const created: ChefGuideItem = {
        id: nextNumericId(st.guides, 1),
        slug: `guide-${Date.now()}`,
        title: p.title || "Custom Culinary Technique",
        track: p.track || "Heat & Methods",
        difficulty: p.difficulty || "Intermediate",
        read_minutes: p.read_minutes || 4,
        summary: p.summary || "Custom kitchen technique note.",
        why_it_works: p.why_it_works || "Controlled heat and seasoning transfer.",
        steps: p.steps || [],
        mistakes: p.mistakes || [],
        keywords: p.keywords || [],
        video_url: p.video_url || "",
        video_title: p.video_title || "",
        favorite: Boolean(p.favorite),
        is_custom: true,
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.guides.unshift(created);
      saveChefState(st);
      return created;
    }
    return st.guides;
  }
  if (path === "/api/chef/school/guides/generate" && method === "POST") {
    const p = body as { topic?: string; track?: string; video_url?: string };
    const created: ChefGuideItem = {
      id: nextNumericId(st.guides, 1),
      slug: `ai-guide-${Date.now()}`,
      title: p.topic || "Mastering High-Heat Sear & Pan Emulsion",
      track: p.track || "Heat & Methods",
      difficulty: "Intermediate",
      read_minutes: 5,
      summary: "Synthetic AI culinary breakdown for controlled Maillard crust and glossy reductions.",
      why_it_works: "Dry surface moisture + preheated fat creates rapid browning before core overcooks.",
      steps: [{ step_num: 1, title: "Pat Dry Thoroughly", detail: "Remove surface moisture before seasoning.", sensory_cue: "Matte protein surface" }],
      mistakes: [{ mistake: "Crowding the pan", fix: "Leave 1 inch between pieces so steam escapes." }],
      keywords: ["sear", "fond", "pan"],
      video_url: p.video_url || "",
      video_title: "",
      favorite: false,
      is_custom: true,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.guides.unshift(created);
    saveChefState(st);
    return created;
  }
  const guideMatch = path.match(/^\/api\/chef\/school\/guides\/(\d+)$/);
  if (guideMatch) {
    const gid = Number(guideMatch[1]);
    if (method === "DELETE") {
      st.guides = st.guides.filter((g) => g.id !== gid);
      saveChefState(st);
      return { deleted: gid };
    }
    const found = st.guides.find((g) => g.id === gid) ?? st.guides[0];
    if (found && method === "PUT") {
      Object.assign(found, body as Partial<ChefGuideItem>, { updated_at: nowIso() });
      saveChefState(st);
    }
    return found;
  }

  const getSchoolChannels = (): ChefYouTubeChannel[] => {
    if (!Array.isArray(st.schoolChannels) || st.schoolChannels.length === 0) {
      st.schoolChannels = [
        { channel_id: "UCdemoChef1", name: "Test Kitchen Techniques (Demo)", handle: "@testkitchen", style: "Technique & Science", description: "Sauce emulsions, knife work, and heat control.", added_at: nowIso() },
        { channel_id: "UCdemoChef2", name: "Weeknight Pantry Studio (Demo)", handle: "@weeknightpantry", style: "Modern Weeknight", description: "30-minute cast iron and pasta riffs.", added_at: nowIso() },
      ];
    }
    return st.schoolChannels;
  };

  if (path === "/api/chef/school/videos" || path === "/api/chef/videos") {
    const channels = getSchoolChannels();
    const savedIds = new Set(st.savedVideoIds ?? ["demo-v1"]);
    const allVideos: ChefVideoItem[] = [
      {
        video_id: "demo-v1",
        title: "Crispy Skin Salmon & Miso Butter Glaze — 3 Pan Control Keys",
        channel_id: "UCdemoChef1",
        channel_name: "Test Kitchen Techniques (Demo)",
        style: "Technique & Science",
        thumbnail_url: getDemoCardSvg("Crispy Skin Salmon", "TECHNIQUE · 8:40", "#f59e0b"),
        video_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        published_at: nowIso(),
        description: "Why drying the skin and moderate medium-high heat yield shatteringly crisp fillets.",
        is_saved: savedIds.has("demo-v1"),
        linked_recipe_id: 1,
      },
      {
        video_id: "demo-v2",
        title: "Emulsifying Creamy Tomato Pasta Off the Burner",
        channel_id: "UCdemoChef2",
        channel_name: "Weeknight Pantry Studio (Demo)",
        style: "Modern Weeknight",
        thumbnail_url: getDemoCardSvg("Pasta Emulsion", "WEEKNIGHT · 11:15", "#fb7185"),
        video_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        published_at: nowIso(),
        description: "Using starchy pasta water and finely grated parmesan off heat for zero graininess.",
        is_saved: savedIds.has("demo-v2"),
        linked_recipe_id: 2,
      },
    ];
    const styleF = query.get("style");
    const chF = query.get("channel_id");
    const savedOnly = query.get("saved_only") === "true";
    const videos = allVideos.filter((v) => {
      if (styleF && styleF !== "all" && v.style !== styleF) return false;
      if (chF && chF !== "all" && v.channel_id !== chF) return false;
      if (savedOnly && !v.is_saved) return false;
      return true;
    });
    return {
      channels,
      styles: ["Technique & Science", "Modern Weeknight"],
      videos,
      saved_count: savedIds.size,
      fetched_at: nowIso(),
    } as ChefVideosFeedResponse;
  }
  if (path === "/api/chef/school/channels" && method === "POST") {
    const p = body as { channel_input?: string; style?: string; description?: string };
    const ch: ChefYouTubeChannel = {
      channel_id: `UCdemo-${Date.now()}`,
      name: p.channel_input || "Custom Culinary Channel",
      handle: "@customchef",
      style: p.style || "General",
      description: p.description || "Custom demo channel",
      added_at: nowIso(),
    };
    getSchoolChannels().push(ch);
    saveChefState(st);
    return ch;
  }
  const schoolChDel = path.match(/^\/api\/chef\/school\/channels\/([^/]+)$/);
  if (schoolChDel && method === "DELETE") {
    const cid = decodeURIComponent(schoolChDel[1]);
    st.schoolChannels = getSchoolChannels().filter((c) => c.channel_id !== cid);
    saveChefState(st);
    return { deleted: cid };
  }
  if (path === "/api/chef/school/videos/save" && method === "POST") {
    const p = body as Partial<ChefVideoItem> & { recipe_id?: number | null };
    const vid = `demo-saved-${Date.now()}`;
    st.savedVideoIds = Array.from(new Set([...(st.savedVideoIds ?? ["demo-v1"]), vid]));
    saveChefState(st);
    return {
      video_id: vid,
      title: p.title || "Saved Technique Clip",
      channel_id: p.channel_id || "",
      channel_name: p.channel_name || "Custom",
      style: p.style || "General",
      thumbnail_url: p.thumbnail_url || getDemoCardSvg("Saved Video", "CHEF SCHOOL", "#f59e0b"),
      video_url: p.video_url || "https://youtube.com",
      published_at: p.published_at || nowIso(),
      description: "",
      is_saved: true,
      linked_recipe_id: p.recipe_id ?? p.linked_recipe_id ?? null,
    } as ChefVideoItem;
  }
  const schoolVidDel = path.match(/^\/api\/chef\/school\/videos\/save\/([^/]+)$/);
  if (schoolVidDel && method === "DELETE") {
    const vid = decodeURIComponent(schoolVidDel[1]);
    st.savedVideoIds = (st.savedVideoIds ?? []).filter((id) => id !== vid);
    saveChefState(st);
    return { deleted: vid };
  }
  if (path === "/api/chef/photos/status") return { ready: false, diffusers_installed: false, cuda_available: false, gpu_name: "Demo Browser", vram_total_gb: 0, vram_free_gb: 0, model_id: "", model_cached: false, pipeline_loaded: false, running: false, tier: "demo", total_target: 0, completed: 0, failed: 0, current_title: "", last_image_url: "", started_at: "", finished_at: "", avg_sec_per_image: 0, error: "", stop_requested: false, missing_cookbook_count: 0, missing_editorial_count: 0, total_with_photos_count: st.recipes.length };

  return { ok: true };
}
