from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

import requests

from ..stocks import youtube as stocks_yt
from .ai_chef import _call_chef_llm_json
from .ingest import import_recipe_from_youtube

CHEF_VIDEO_CACHE_TTL_SECONDS = 600
_CHEF_VIDEO_DB_CACHE_KEY = "chef_school_videos_cache_json"
_CHEF_YT_LOCK = threading.Lock()
_CHEF_YT_CACHE: Dict[str, Any] = {"ts": None, "videos": None}
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

DEFAULT_CHEF_YOUTUBE_CHANNELS: List[Tuple[str, str, str, str, str]] = [
    (
        "UCqqJQ_cXSat0KIAVfIfKkVA",
        "J. Kenji López-Alt",
        "@JKenjiLopezAlt",
        "Technique & Science",
        "First-person POV cooking, wok craft, and food science",
    ),
    (
        "UCn5fhcGRrCvrmFibPbT6q1A",
        "Brian Lagerstrom",
        "@BrianLagerstrom",
        "Modern Weeknight",
        "Restaurant-grade weeknight dinners, breads, and smart prep",
    ),
    (
        "UCxAS_aK7sS2x_bqnlJHDSHw",
        "America's Test Kitchen",
        "@AmericasTestKitchen",
        "Test Kitchen",
        "Rigorously tested classics, method comparisons, and gear reviews",
    ),
    (
        "UCRIZtPl9nb9RiXc9btSTQNw",
        "Food Wishes",
        "@foodwishes",
        "Everyday Classics",
        "Chef John's approachable classics, sauces, and global comfort food",
    ),
    (
        "UCdTLhjAGVI_XDAuXrobtI6Q",
        "Helen Rennie",
        "@helenrennie",
        "Culinary School",
        "French-rooted fundamentals, knife skills, and kitchen technique",
    ),
    (
        "UCbyjYRUS9gADwAGuUxcfVcA",
        "Sip and Feast",
        "@SipandFeast",
        "Italian",
        "Authentic Italian and Italian-American sauces, pasta, and Sunday classics",
    ),
    (
        "UC54SLBnD5k5U3Q6N__UjbAw",
        "Chinese Cooking Demystified",
        "@ChineseCookingDemystified",
        "Chinese & Wok",
        "Regional Chinese cooking, wok technique, and pantry deep dives",
    ),
    (
        "UC27C_HWo-UmKkdWGsRJZ8EA",
        "Pailin's Kitchen",
        "@PailinsKitchen",
        "Thai & SE Asian",
        "Hot Thai Kitchen — curry pastes, stir-fries, and balanced Thai flavors",
    ),
    (
        "UCvBtKQaoDhsHkrvtLjSAhyw",
        "Just One Cookbook",
        "@justonecookbook",
        "Japanese",
        "Home-style Japanese essentials, dashi, ramen, and bento staples",
    ),
    (
        "UC7GcvD-x1gnb8zfsXR5Chxg",
        "Rick Bayless",
        "@rickbayless",
        "Mexican",
        "Regional Mexican cooking, roasted salsas, moles, and tacos",
    ),
    (
        "UCselvHbb5ah0sEqZrFa-7nA",
        "Mad Scientist BBQ",
        "@MadScientistBBQ",
        "BBQ & Live Fire",
        "Brisket, ribs, fire management, and smoking science",
    ),
    (
        "UCvw6Y1kr_8bp6B5m1dqNyiw",
        "Claire Saffitz x Dessert Person",
        "@CSaffitz",
        "Baking & Pastry",
        "Scratch baking, laminated doughs, cakes, and pastry technique",
    ),
]

VALID_GUIDE_TRACKS: List[str] = [
    "Knife Skills",
    "Heat & Methods",
    "Sauces & Flavor",
    "Equipment Mastery",
    "Baking & Dough",
    "Food Science",
]

SEED_CHEF_GUIDES: List[Dict[str, Any]] = [
    {
        "slug": "onion-dice-knife-grip",
        "title": "Pinch Grip & Clean Onion Dice",
        "track": "Knife Skills",
        "difficulty": "Foundation",
        "read_minutes": 4,
        "summary": "Fast, tear-free, uniform diced onions using the chef pinch grip, claw hand, and three clean planes.",
        "why_it_works": "Keeping the hairy root end intact holds all onion layers together as a natural handle so pieces never slide around mid-cut, while keeping cell damage low reduces eye-watering sulfur compounds.",
        "steps": [
            {"step_num": 1, "title": "Lock the Pinch Grip", "detail": "Pinch the base of the steel blade (just ahead of the bolster) between thumb and index knuckle, wrapping the remaining three fingers loosely around the handle.", "sensory_cue": "Knife feels balanced like an extension of your forearm, not handle-heavy."},
            {"step_num": 2, "title": "Set the Claw & Halve", "detail": "Slice off only the stem tip, stand the flat end down, and slice straight down through the root end. Peel papery outer skin.", "sensory_cue": "Clean flat cut keeps the half steady on the board with zero wobble."},
            {"step_num": 3, "title": "Radial Vertical Cuts", "detail": "Lay half cut-side down. Curl your guide fingers into a claw and make radial vertical slices stopping 1/4 inch shy of the root end.", "sensory_cue": "Knuckles lightly graze the flat blade side to dictate exact dice width."},
            {"step_num": 4, "title": "Cross-Cut Dice (Skip Horizontal If Fine)", "detail": "Slice across perpendicular to your vertical cuts with a forward-downward push motion until you reach the root hinge, then chop around the root.", "sensory_cue": "Quiet slice sound rather than a dull slam on the board."},
        ],
        "mistakes": [
            {"mistake": "Holding only the wooden/plastic handle like a hammer", "fix": "Move thumb and index finger onto the blade steel itself for lateral control."},
            {"mistake": "Cutting off the root end first", "fix": "Leave the root attached until the very last cuts so the onion stays locked together."},
        ],
        "keywords": ["dice", "finely diced", "brunoise", "mince", "julienne"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "chiffonade-herb-prep",
        "title": "Chiffonade & Delicate Herb Prep",
        "track": "Knife Skills",
        "difficulty": "Foundation",
        "read_minutes": 3,
        "summary": "Silky, unbruised ribbons of basil, mint, sage, and spinach that stay vibrant green instead of turning black.",
        "why_it_works": "Crushing fragile leaf cells with a dull blade or repeated rocking chops releases polyphenol oxidase, browning the cut edges within seconds. A single clean draw-slice shears cells cleanly.",
        "steps": [
            {"step_num": 1, "title": "Dry Completely", "detail": "Pat rinsed leaves bone-dry in a paper towel or salad spinner; water films make stacks slip and bruise.", "sensory_cue": "Leaves feel velvety dry, not slick."},
            {"step_num": 2, "title": "Stack Largest to Smallest", "detail": "Remove woody stems, stack 6–10 leaves flat neatly on top of one another, then roll tightly lengthwise into a slim cigar.", "sensory_cue": "Compact cylinder about the thickness of a marker."},
            {"step_num": 3, "title": "One Draw Stroke Per Ribbon", "detail": "Use a razor-sharp knife in a forward gliding slice (no straight-down crushing chop) to shave fine crosswise ribbons.", "sensory_cue": "Bright green scent without wet herb puddles on the cutting board."},
        ],
        "mistakes": [
            {"mistake": "Rocking the blade back and forth over the herbs multiple times", "fix": "Stop after one clean pass per cut; re-chopping turns basil into dark paste."},
        ],
        "keywords": ["chiffonade", "ribbon", "thinly sliced herbs"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "spatchcock-chicken",
        "title": "Spatchcocking (Butterflying) Poultry",
        "track": "Knife Skills",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": "Flatten a whole chicken or turkey in 90 seconds so breasts and thighs finish juicy at the exact same moment.",
        "why_it_works": "A traditional bird shields the thighs below while exposing breast meat up top, drying the breast before thighs hit 175°F. Removing the backbone exposes thighs directly to oven air and cuts roast time by 35%.",
        "steps": [
            {"step_num": 1, "title": "Orient Breast-Side Down", "detail": "Set the bird on a sturdy board with legs pointing toward you and backbone facing up.", "sensory_cue": "Neck cavity faces away; tail points toward your body."},
            {"step_num": 2, "title": "Snip Along Both Sides of Spine", "detail": "Using heavy kitchen shears, cut cleanly right along one side of the backbone from tail to neck, then repeat on the other side. Save spine for stock.", "sensory_cue": "Firm cartilage snaps cleanly through the ribs."},
            {"step_num": 3, "title": "Crack & Flatten Breastbone", "detail": "Flip breast-side up, place the heel of your palm firmly over the center keel bone, and push straight down until it pops flat.", "sensory_cue": "Audible crack and all four limbs lie in one flat plane."},
            {"step_num": 4, "title": "Tuck Wing Tips", "detail": "Fold wing tips behind the shoulders so they do not scorch during high-heat roasting.", "sensory_cue": "Even, compact oval silhouette ready for dry-brining."},
        ],
        "mistakes": [
            {"mistake": "Cutting too wide and taking thigh meat off with the spine", "fix": "Keep shear blades hugged tightly against the ribs within 1/2 inch of the spine."},
        ],
        "keywords": ["spatchcock", "butterfly", "backbone"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "reverse-sear-steak",
        "title": "Reverse Sear & Hard Cast-Iron Crust",
        "track": "Heat & Methods",
        "difficulty": "Intermediate",
        "read_minutes": 6,
        "summary": "Edge-to-edge rosy medium-rare inside with a shatteringly crisp mahogany crust and almost zero gray band.",
        "why_it_works": "Slow low-oven roasting (225–250°F) brings thick steaks gently to target internal temp while evaporating surface moisture. A dry surface hits 300°F+ Maillard browning almost instantly in smoking-hot cast iron.",
        "steps": [
            {"step_num": 1, "title": "Gentle Low-Oven Roast", "detail": "Set dry-brined 1.5-inch+ steak on a wire rack over a sheet pan at 250°F until center reads 112–115°F for medium-rare (about 30–45 min).", "sensory_cue": "Exterior looks matte and dry, never wet or steamed."},
            {"step_num": 2, "title": "Cool & Dry During Preheat", "detail": "Rest steak on the rack for 10 minutes while heating a heavy cast-iron skillet over medium-high heat with high-smoke-point oil.", "sensory_cue": "Oil shimmers with faint wisps of white smoke."},
            {"step_num": 3, "title": "Hard Sear & Flip Frequently", "detail": "Sear 45–60 seconds per side, flipping once or twice, pressing gently for full contact. Drop heat, add cold butter, smashed garlic, and thyme, and tilt pan to baste 30 seconds.", "sensory_cue": "Deep chestnut crust forms and butter foams nutty-brown."},
            {"step_num": 4, "title": "Minimal Rest", "detail": "Unlike high-heat cooking, a reverse-seared steak has almost no internal pressure gradient — rest just 5 minutes and slice.", "sensory_cue": "Uniform pink wall-to-wall with juices locked inside."},
        ],
        "mistakes": [
            {"mistake": "Pulling from the oven at final 135°F target before searing", "fix": "Pull 15–20°F below target to leave room for the skillet sear and baste."},
            {"mistake": "Using extra-virgin olive oil or butter from second zero", "fix": "Start with avocado/canola oil, then drop heat and add butter only at the final 30 seconds."},
        ],
        "keywords": ["reverse sear", "hard sear", "maillard", "rest steak"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "deglaze-pan-sauce",
        "title": "Deglazing & Building a Restaurant Pan Sauce",
        "track": "Sauces & Flavor",
        "difficulty": "Foundation",
        "read_minutes": 5,
        "summary": "Turn caramelized browned bits left after searing meat into a glossy, clingy pan sauce in under 4 minutes.",
        "why_it_works": "Hundreds of savory Maillard flavor compounds adhere to the pan as fond. Alcohol and broth dissolve both fat-soluble and water-soluble aromatics, while whisking cold butter off-heat creates a thick, silky emulsion.",
        "steps": [
            {"step_num": 1, "title": "Manage Fond Color (Not Burned)", "detail": "After pulling chicken, chops, or steak onto a resting plate, pour off excess burned fat, leaving ~1 tbsp clean fat and mahogany-brown (not jet black) fond.", "sensory_cue": "Toasty roasted aroma, never acrid charcoal."},
            {"step_num": 2, "title": "Sweat Aromatics Briefy", "detail": "Toss in minced shallots and thyme over medium heat for 45 seconds so moisture loosens fond slightly.", "sensory_cue": "Sizzle softens as shallots turn translucent."},
            {"step_num": 3, "title": "Deglaze & Reduce by Half", "detail": "Pour in 1/2 cup dry white wine or stock and scrape immediately with a flat wooden spoon until nothing sticks. Simmer briskly until reduced by half.", "sensory_cue": "Wooden spoon glides freely across clean pan bottom."},
            {"step_num": 4, "title": "Mount With Cold Butter Off Heat", "detail": "Add 1/2 cup stock (and resting juices), simmer until spoon-coating, kill the burner completely, and swirl in 2 tbsp cold cubed butter + lemon squeeze.", "sensory_cue": "Sauce turns glossy, opaque, and coats the back of a spoon without separating."},
        ],
        "mistakes": [
            {"mistake": "Boiling the sauce after adding cold butter", "fix": "Always remove pan from heat before whisking in butter so the emulsion stays creamy rather than greasy."},
        ],
        "keywords": ["deglaze", "deglazing", "fond", "pan sauce", "browned bits", "mount with butter"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "dry-brining",
        "title": "Dry-Brining Meat & Poultry",
        "track": "Food Science",
        "difficulty": "Foundation",
        "read_minutes": 4,
        "summary": "Season meat with kosher salt 4–24 hours ahead on a rack in the fridge for juicy interiors and glass-crisp skin.",
        "why_it_works": "Salt initially draws moisture out via osmosis, dissolves into a concentrated brine, and then diffuses back inside where it unwinds muscle proteins so they retain moisture during cooking — while fridge air dries the skin.",
        "steps": [
            {"step_num": 1, "title": "Weigh or Measure Kosher Salt", "detail": "Use roughly 1/2 tsp Diamond Crystal kosher salt (or 1/4 tsp Morton/table salt) per pound evenly over all surfaces.", "sensory_cue": "Light, even snowfall coverage — never a thick crust."},
            {"step_num": 2, "title": "Elevate on a Wire Rack Uncovered", "detail": "Place salted cuts on a wire rack inside a rimmed sheet pan in the refrigerator so cold air circulates underneath too.", "sensory_cue": "After 12 hours, poultry skin turns slightly translucent and papery dry."},
            {"step_num": 3, "title": "No Rinse, Skip Extra Salt at Sear", "detail": "Pat any stray bead of moisture dry, brush lightly with oil, add fresh black pepper, and cook — do not add salt before tasting.", "sensory_cue": "Sears immediately with minimal steam splatter."},
        ],
        "mistakes": [
            {"mistake": "Salting inside a sealed plastic bag with no airflow", "fix": "Leave uncovered on a rack if you want crispy skin or deep crust."},
        ],
        "keywords": ["dry brine", "dry-brine", "dry-brined", "salt ahead"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "braising-mastery",
        "title": "Low-and-Slow Braising Without Dry Meat",
        "track": "Heat & Methods",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": "Transform tough, collagen-rich cuts like short ribs and chuck roast into succulent, spoon-tender feasts.",
        "why_it_works": "Collagen breaks into rich, lip-coating gelatin slowly above 160°F, while boiling at 212°F squeezes moisture out of muscle fibers. Gentle oven braising at 275–300°F with the lid ajar holds the pot around 185–195°F.",
        "steps": [
            {"step_num": 1, "title": "Brown Deeply in Batches", "detail": "Dry tough cuts thoroughly, sear in a Dutch oven leaving space between pieces so meat browns instead of steaming.", "sensory_cue": "Deep chestnut crust forms on at least two faces."},
            {"step_num": 2, "title": "Build Aromatics & Partially Submerge", "detail": "Cook mirepoix and tomato paste, deglaze with wine, then nestle meat back in so liquid comes only halfway to two-thirds up the meat.", "sensory_cue": "Islands of browned meat stay exposed above the simmering line."},
            {"step_num": 3, "title": "Gentle Bare Simmer (Lid Slightly Ajar)", "detail": "Transfer covered Dutch oven (lid cracked 1/4 inch) to a 275–300°F oven for 2.5–4 hours instead of boiling on the stovetop.", "sensory_cue": "Just an occasional lazy bubble breaking the surface, never a rolling boil."},
            {"step_num": 4, "title": "Skim & Cool in Liquid If Ahead", "detail": "When a paring knife slides in with zero resistance, rest meat in the pot, skim fat, and brighten sauce with cider vinegar or lemon.", "sensory_cue": "Meat yields cleanly under a fork without stringy chew."},
        ],
        "mistakes": [
            {"mistake": "Submerging the meat 100% under liquid and boiling fiercely", "fix": "Keep liquid 2/3 up the sides and crack the lid in a 285°F oven for temperature moderation."},
        ],
        "keywords": ["braise", "braising", "braised", "fork-tender"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "emulsifying-sauces",
        "title": "Emulsions: Vinaigrettes, Pasta Water & Pan Sauces",
        "track": "Sauces & Flavor",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": "Keep oil, fat, and water-based liquids bound in a lush, stable emulsion that never separates on the plate.",
        "why_it_works": "Fats and water naturally repel. Mechanical shear (whisking or shaking) shatters oil into micro-droplets while emulsifiers like mustard lecithin, egg yolk, butter dairy solids, or starchy pasta water coat droplets so they cannot coalesce.",
        "steps": [
            {"step_num": 1, "title": "Start With Water + Emulsifier", "detail": "Whisk vinegar/lemon juice together with Dijon mustard (or egg yolk / starchy pasta cooking water) first before introducing oil.", "sensory_cue": "Opaque, speckled suspension ready to catch fat."},
            {"step_num": 2, "title": "Drizzle Fat Slowly Under Whisk", "detail": "Add olive oil or melted butter drop by drop at first while whisking vigorously until viscosity builds, then pour in a thin stream.", "sensory_cue": "Mixture thickens into a velvety ribbon that clings cleanly to greens or noodles."},
            {"step_num": 3, "title": "Pasta Sauce Rescue (Toss + Splash)", "detail": "Always finish al-dente pasta in the skillet with 1/3 cup starchy pasta water and cheese/butter off direct high flame, tossing energetically.", "sensory_cue": "Water + fat snaps from soupy puddles into creamy glossy glaze."},
        ],
        "mistakes": [
            {"mistake": "Dumping cold parmesan onto dry pasta over high heat", "fix": "Toss off-heat with starchy pasta water first so cheese melts smoothly instead of clumping."},
        ],
        "keywords": ["emulsify", "emulsion", "emulsified", "pasta water", "vinaigrette", "aioli"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "roux-and-mother-sauces",
        "title": "Roux Stages & The 5 Mother Sauces",
        "track": "Sauces & Flavor",
        "difficulty": "Foundation",
        "read_minutes": 5,
        "summary": "Master equal-parts flour and fat across white, blond, and dark roux to unlock creamy gratins, veloutés, and gumbos.",
        "why_it_works": "Coating starch granules in fat prevents raw flour clumps when hot liquid hits, while longer cooking browns proteins/starches for deeper roasted flavor in exchange for slightly less thickening power.",
        "steps": [
            {"step_num": 1, "title": "Measure 1:1 Flour to Fat by Weight", "detail": "Melt 2 tbsp butter (or oil for dark gumbo roux) over medium heat and whisk in 2 tbsp all-purpose flour.", "sensory_cue": "Mixture foams gently like wet sand."},
            {"step_num": 2, "title": "Cook to Desired Stage", "detail": "White (2 min, béchamel/mac & cheese), Blond (5 min, velouté/pot pie), Brown (12–15 min, gravy/étouffée), Dark Chocolate (25–40 min, gumbo).", "sensory_cue": "Aroma shifts from raw flour paste → toasted crackers → peanut butter → dark roasted nuts."},
            {"step_num": 3, "title": "Whisk Liquid In Gradually & Boil 2 Min", "detail": "Add cold or warm milk/stock slowly at first while whisking smooth, then bring to a full gentle simmer for 2 minutes to reach peak thickness.", "sensory_cue": "Roux hits full viscosity only once liquid reaches a simmer."},
        ],
        "mistakes": [
            {"mistake": "Dumping all milk in at once and wondering why lumps won't dissolve", "fix": "Splash in 1/4 cup first to make a smooth paste, then stream in the rest."},
        ],
        "keywords": ["roux", "bechamel", "béchamel", "veloute", "velouté", "hollandaise", "mornay"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "tempering-eggs",
        "title": "Tempering Eggs & Dairy Without Scrambling",
        "track": "Heat & Methods",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": "Slide egg yolks, cream, or sour cream into piping-hot soups, custards, and carbonara with zero curdling.",
        "why_it_works": "Egg yolks coagulate abruptly around 150–158°F when shocked by boiling liquid. Slowly ladling hot base into whisked eggs raises temperature evenly while diluting proteins before they return to the pot.",
        "steps": [
            {"step_num": 1, "title": "Whisk Eggs in a Heatproof Bowl", "detail": "Beat yolks or eggs (plus grated cheese or sugar) thoroughly in a wide mixing bowl resting on a damp towel so it stays put.", "sensory_cue": "Smooth, pale ribbon with zero unbroken whites."},
            {"step_num": 2, "title": "Ladle Hot Liquid Slowly While Whisking", "detail": "Dribble 2 tbsp of hot broth/cream at a time into the eggs while whisking nonstop until 1/2 to 1 cup has been incorporated and bowl feels warm.", "sensory_cue": "Mixture feels warm to the touch and stays completely fluid."},
            {"step_num": 3, "title": "Finish Off Direct Boil", "detail": "Pour tempered mixture back into the pot over low or residual off-heat, stirring gently until nappe (coats wooden spoon — 170–175°F for custards).", "sensory_cue": "Draw a finger across the back of the spoon and the trail holds clean."},
        ],
        "mistakes": [
            {"mistake": "Pouring cold beaten eggs directly into simmering soup or pasta", "fix": "Always drop the burner off and temper in small hot ladles first."},
        ],
        "keywords": ["temper", "tempering", "custard", "carbonara", "curdle"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "blanch-and-shock",
        "title": "Blanching & Ice-Bath Shocking Vegetables",
        "track": "Heat & Methods",
        "difficulty": "Foundation",
        "read_minutes": 3,
        "summary": "Lock jewel-bright green color and crisp-tender snap into green beans, broccoli, asparagus, and tomatoes.",
        "why_it_works": "Rapid salted boiling drives out trapped air pockets (revealing vibrant chlorophyll) and disables browning enzymes; plunging into ice water stops carryover cooking instantaneously so veggies never go olive-drab.",
        "steps": [
            {"step_num": 1, "title": "Prep Ice Bath Before Turning On Stove", "detail": "Fill a large bowl half with ice cubes and cold water right beside the stove.", "sensory_cue": "Ice water ready before anything hits the pot."},
            {"step_num": 2, "title": "Use a Big Pot & Generous Salt", "detail": "Boil at least 4 quarts water with 1–2 tbsp kosher salt so water barely drops off the boil when veggies go in.", "sensory_cue": "Rapid recovery boil within 15 seconds."},
            {"step_num": 3, "title": "Plunge Straight Into Ice Water", "detail": "Scoop tender-crisp greens out at 60–120 seconds with a spider strainer directly into the ice bath until chilled through, then drain dry.", "sensory_cue": "Emerald-green color pops and stems snap cleanly."},
        ],
        "mistakes": [
            {"mistake": "Using a small saucepan where water cools down for 3 minutes", "fix": "Use a wide stockpot and cook in small batches for rapid heat transfer."},
        ],
        "keywords": ["blanch", "blanching", "ice bath", "parboil"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "high-heat-stir-fry",
        "title": "High-Heat Stir-Fry, Batching & Velveting",
        "track": "Heat & Methods",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": "Restaurant-style smoky char and tender meat on an ordinary home range without soggy, steamed vegetables.",
        "why_it_works": "Home burners put out ~12,000 BTU vs. 100,000+ in wok restaurants. Cooking meat and tough veggies in small single-layer batches prevents temperature crash, while a tiny cornstarch + baking soda velvet protects sliced meat.",
        "steps": [
            {"step_num": 1, "title": "Finish ALL Prep Before Ignition", "detail": "Mix sauce in a cup, mince aromatics, and slice everything uniform thickness — stir-frying moves far too fast to chop mid-cook.", "sensory_cue": "Everything laid out in bowls next to the stove (mise en place)."},
            {"step_num": 2, "title": "Velvet Sliced Meat Briefly", "detail": "Toss thin-sliced chicken, beef, or pork with soy sauce, Shaoxing wine, 1 tsp cornstarch, and a pinch (1/4 tsp) baking soda 15 minutes ahead.", "sensory_cue": "Meat looks matte-velvety and stays absurdly tender."},
            {"step_num": 3, "title": "Sear in Batches & Recombine at End", "detail": "Preheat carbon-steel wok or cast-iron skillet smoking hot. Sear meat 70% done and remove. Blast veggies until blistered, toss aromatics 15 seconds, return meat, and pour sauce around hot pan rim.", "sensory_cue": "Sauce bubbles instantly into a shiny clingy lacquer."},
        ],
        "mistakes": [
            {"mistake": "Dumping 2 lbs of cold meat and cold broccoli into the wok at once", "fix": "Sear meat alone in a single layer, remove it, cook veggies, then reunite."},
        ],
        "keywords": ["stir-fry", "stir fry", "velvet", "velveting", "wok hei"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "cast-iron-care",
        "title": "Seasoning, Cooking & Cleaning Cast Iron",
        "track": "Equipment Mastery",
        "difficulty": "Foundation",
        "read_minutes": 4,
        "summary": "Zero-stress cast iron mastery: preheat evenly, clean with warm water and mild soap, and never baby a pan unnecessarily.",
        "why_it_works": "Polymerized oil forms a hard, slick carbon lattice chemically bonded to iron pores. Cast iron conducts heat slowly but holds immense thermal mass, so medium preheating prevents hot-spot sticking.",
        "steps": [
            {"step_num": 1, "title": "Preheat Low and Slow (4–5 Minutes)", "detail": "Warm empty skillet over medium-low/medium until the handle base feels warm before adding oil and protein.", "sensory_cue": "Even radiant heat above the center and edges alike."},
            {"step_num": 2, "title": "Let Food Release Naturally", "detail": "If steak or chicken skin grabs on contact, wait 60 seconds — proteins unstick themselves once a brown crust forms.", "sensory_cue": "Edge lifts cleanly when nudged with a thin metal spatula."},
            {"step_num": 3, "title": "Wash Warm, Dry Over Flame, Micro-Oil", "detail": "De-gunk stuck bits with warm water, a stiff brush or chainmail (a drop of modern dish soap won't hurt!), dry over low burner 60 seconds, and buff in 1/4 tsp neutral oil until it looks completely dry.", "sensory_cue": "Matte satin sheen — never sticky or pooled oil."},
        ],
        "mistakes": [
            {"mistake": "Quenching a smoking-hot skillet under cold faucet water", "fix": "Let cool slightly first to avoid thermal shock warping or cracking."},
            {"mistake": "Leaving too much oil in the oven when seasoning", "fix": "Wipe it like you accidentally poured it and are trying to remove every drop."},
        ],
        "keywords": ["cast iron", "cast-iron", "smoke point"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "stainless-leidenfrost",
        "title": "Non-Stick Stainless Steel (Leidenfrost Water Test)",
        "track": "Equipment Mastery",
        "difficulty": "Foundation",
        "read_minutes": 3,
        "summary": "Cook eggs, delicate fish, and chicken cutlets in clad stainless steel with zero sticking and gorgeous pan-sauce fond.",
        "why_it_works": "Warming dry stainless steel expands microscopic metal pores; when hot enough that water forms a vapor cushion (Leidenfrost effect), oil and food glide across a cushion rather than locking into cold steel.",
        "steps": [
            {"step_num": 1, "title": "Dry Preheat on Medium", "detail": "Heat your dry stainless skillet over medium heat for 2–3 minutes before adding any fat.", "sensory_cue": "Pan radiates steady warmth."},
            {"step_num": 2, "title": "The 1/4-Tsp Water Drop Test", "detail": "Flick a single drop of tap water onto the pan. If it sizzles and evaporates, keep heating. When it beads into a single mercury-like ball gliding seamlessly across the pan, it's ready.", "sensory_cue": "Single spinning bead dancing across steel without fizzing."},
            {"step_num": 3, "title": "Swirl Oil, Then Add Food", "detail": "Wipe water out, add oil (it will shimmer immediately), wait 5 seconds, drop heat slightly if cooking eggs, and cook.", "sensory_cue": "Oil ripples immediately like water."},
        ],
        "mistakes": [
            {"mistake": "Putting oil in a cold stainless pan or overheating dry steel on Max High", "fix": "Always heat dry on Medium until the water-ball test passes."},
        ],
        "keywords": ["stainless", "leidenfrost", "mercury ball", "shimmering"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "yeast-dough-hydration",
        "title": "Yeast, Proofing & Windowpane Dough Check",
        "track": "Baking & Dough",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": "Stop guessing flour amounts and rise clocks — read gluten development and proof readiness with your eyes and fingers.",
        "why_it_works": "Flour humidity varies daily and yeast speed depends on dough temperature. Reading elastic gluten sheets (the windowpane test) and spring-back poke tests guarantees airy crumb every time.",
        "steps": [
            {"step_num": 1, "title": "Check Water Temp & Yeast", "detail": "Aim for lukewarm 100–110°F water (warm bath feel, never hot above 120°F which kills yeast). Instant yeast can mix directly into flour; active dry blooms in warm water 5 minutes.", "sensory_cue": "Creamy foam cap within 5 minutes confirms active dry yeast is alive."},
            {"step_num": 2, "title": "Knead or Stretch-and-Fold to Windowpane", "detail": "Pinch off a walnut-sized dough ball and gently stretch it between four fingers toward a light source.", "sensory_cue": "Stretches paper-thin enough for light to shine through without tearing."},
            {"step_num": 3, "title": "Poke Test Before Baking", "detail": "Flour a fingertip and poke 1/2 inch into proofed shaped dough: springs straight back = underproofed; fills back slowly leaving a slight dimple = bake now; stays collapsed = overproofed.", "sensory_cue": "Slow, pillowy rebound leaving a soft shallow dent."},
        ],
        "mistakes": [
            {"mistake": "Relying strictly on cup measures and timer minutes instead of visual cues", "fix": "Weigh flour in grams when possible and watch for doubled volume + poke test."},
        ],
        "keywords": ["proof", "proofing", "knead", "windowpane", "bloom yeast", "soft peaks", "stiff peaks"],
        "video_url": "",
        "video_title": "",
    },
    {
        "slug": "salt-fat-acid-heat-balancing",
        "title": "Tasting & Fixing Flavor (Salt, Acid, Fat, Heat)",
        "track": "Food Science",
        "difficulty": "Foundation",
        "read_minutes": 4,
        "summary": "Diagnostic checklist for when a dish tastes flat, heavy, overly salty, or one-dimensional right before plating.",
        "why_it_works": "Salt amplifies aroma perception, acid cuts richness and lifts brightness on the palate, fat carries spices/rounds sharp edges, and heat provides sparkle. Most 'something is missing' dishes actually need acid, not more salt.",
        "steps": [
            {"step_num": 1, "title": "Taste First With Neutral Expectancy", "detail": "Ask: is it bland/hollow (needs salt), heavy/dull/muddy (needs acid), sharp/tinny (needs fat or pinch of sugar), or flat at the finish (needs fresh herb/chili/warmth)?", "sensory_cue": "Compare a small spoonful with a squeeze of lemon before doctoring the whole pot."},
            {"step_num": 2, "title": "Brighten With Acid Last", "detail": "Off heat, stir in 1 tsp fresh lemon juice, sherry vinegar, rice vinegar, or tomato paste depending on cuisine.", "sensory_cue": "Dish suddenly tastes 'bigger' and flavors separate cleanly on the tongue."},
            {"step_num": 3, "title": "Round Out Excesses", "detail": "Too salty? Dilute with unsalted stock, starchy potatoes/rice, or acid + cream. Too spicy? Add dairy fat, nut butter, or sweetness.", "sensory_cue": "Balanced linger with no single harsh note dominating."},
        ],
        "mistakes": [
            {"mistake": "Keep dumping in extra salt or dried herbs when a soup actually lacks brightness", "fix": "Test a single spoonful with 2 drops of vinegar or lemon juice first."},
        ],
        "keywords": ["adjust seasoning", "brighten", "finish with lemon", "balance"],
        "video_url": "",
        "video_title": "",
    },
]

KITCHEN_REFERENCE_DATA: Dict[str, Any] = {
    "temperatures": [
        {"item": "Beef / Lamb — Rare", "target_f": "120–125°F", "pull_f": "115–120°F", "notes": "Cool red center; carry-over +5°F during rest"},
        {"item": "Beef / Lamb — Medium Rare", "target_f": "130–135°F", "pull_f": "125–128°F", "notes": "Sweet spot for ribeye, NY strip, tenderloin, rack of lamb"},
        {"item": "Beef / Lamb — Medium", "target_f": "140–145°F", "pull_f": "135–138°F", "notes": "Warm pink center; good for fattier cuts if preferred firmer"},
        {"item": "Ground Beef / Burgers / Meatloaf", "target_f": "160°F", "pull_f": "155–160°F", "notes": "USDA safe minimum for ground meats"},
        {"item": "Pork Chops & Tenderloin", "target_f": "145°F", "pull_f": "140°F", "notes": "3-minute rest; blush pink inside is safe and dramatically juicier"},
        {"item": "Pork Shoulder / Brisket / Pulled Cuts", "target_f": "195–205°F", "pull_f": "195–203°F", "notes": "Probe should slide in like warm butter (collagen melt)"},
        {"item": "Chicken / Turkey Breast", "target_f": "165°F (or 155°F held 1m)", "pull_f": "152–158°F", "notes": "Pull at 155°F and rest 5 min for remarkably juicy white meat"},
        {"item": "Chicken Thighs & Legs", "target_f": "175–185°F", "pull_f": "175°F", "notes": "Dark meat tastes silky when fat and connective tissue render higher"},
        {"item": "Salmon / Steelhead Trout", "target_f": "125–130°F", "pull_f": "120–125°F", "notes": "Translucent, tender flakes (145°F is firm/well-done)"},
        {"item": "White Fish (Cod, Halibut, Sea Bass)", "target_f": "135–140°F", "pull_f": "132–135°F", "notes": "Opaque pearl-white and just starting to flake"},
        {"item": "Custards / Crème Anglaise / Lemon Curd", "target_f": "175–180°F", "pull_f": "175°F", "notes": "Thickens cleanly on spoon; above 185°F yolks scramble"},
        {"item": "Lean Artisan Bread (Sourdough / Baguette)", "target_f": "205–210°F", "pull_f": "205°F", "notes": "Hollow thump on bottom + gelatinized crumb"},
        {"item": "Enriched Bread / Brioche / Cinnamon Rolls", "target_f": "190°F", "pull_f": "188–190°F", "notes": "Higher sugar/butter sets softer at 190°F"},
    ],
    "substitutions": [
        {"missing": "Buttermilk (1 cup)", "substitute": "1 cup whole milk + 1 tbsp lemon juice or white vinegar (wait 5 min), OR 3/4 cup plain yogurt + 1/4 cup milk", "ratio": "1 : 1", "best_for": "Pancakes, biscuits, brining fried chicken, quick breads"},
        {"missing": "Heavy Cream (1 cup cooking)", "substitute": "3/4 cup whole milk + 1/4 cup melted unsalted butter (does NOT whip), OR full-fat coconut milk", "ratio": "1 : 1", "best_for": "Pasta sauces, soups, curries, mashed potatoes"},
        {"missing": "Crème Fraîche (1 cup)", "substitute": "1 cup sour cream OR 3/4 cup mascarpone + 1/4 cup buttermilk", "ratio": "1 : 1", "best_for": "Soups, pan sauces, savory tarts (note: sour cream curdles at high boil)"},
        {"missing": "Cake Flour (1 cup)", "substitute": "3/4 cup + 2 tbsp all-purpose flour + 2 tbsp cornstarch (sift twice)", "ratio": "1 : 1", "best_for": "Sponge cakes, biscuits, tender muffins"},
        {"missing": "Self-Rising Flour (1 cup)", "substitute": "1 cup all-purpose flour + 1 1/2 tsp baking powder + 1/4 tsp fine salt", "ratio": "1 : 1", "best_for": "Drop biscuits, pancakes, cobblers"},
        {"missing": "Brown Sugar (1 cup)", "substitute": "1 cup granulated sugar + 1 tbsp molasses (light) or 2 tbsp (dark)", "ratio": "1 : 1", "best_for": "Cookies, marinades, BBQ rubs, sauces"},
        {"missing": "Unsalted Butter (1 cup baking)", "substitute": "1 cup salted butter and omit 1/4 tsp salt per stick in the recipe", "ratio": "1 : 1", "best_for": "Cakes, cookies, sauces, frosting"},
        {"missing": "Egg (1 large baking binder)", "substitute": "1/4 cup unsweetened applesauce, OR 1 tbsp ground flaxseed + 3 tbsp warm water (rest 5 min)", "ratio": "1 egg : 1/4 cup", "best_for": "Muffins, quick breads, brownies (does not replace meringue)"},
        {"missing": "Dry White Wine (cooking/deglazing)", "substitute": "Equal chicken/veggie broth + 1 tsp white wine vinegar or lemon juice per 1/2 cup", "ratio": "1 : 1", "best_for": "Pan sauces, risotto, mussels, braises"},
        {"missing": "Shaoxing Rice Wine", "substitute": "Dry pale sherry (closest match!), OR mirin + pinch less sugar, OR broth + 1/2 tsp rice vinegar", "ratio": "1 : 1", "best_for": "Stir-fry marinades, braised pork belly, dumplings"},
        {"missing": "Mirin", "substitute": "1 tbsp dry sake or white wine + 1 tsp sugar", "ratio": "1 tbsp : 1 tbsp", "best_for": "Teriyaki, miso salmon glaze, ramen tare"},
        {"missing": "Fish Sauce", "substitute": "Soy sauce + squeeze of lime + 1 minced anchovy fillet (or Worcestershire in savory Western stews)", "ratio": "1 : 1", "best_for": "Curries, dressings, umami depth in chili or ragù"},
        {"missing": "Shallots (1 medium)", "substitute": "3 tbsp finely minced yellow/red onion + a tiny pinch minced garlic", "ratio": "1 : 3 tbsp", "best_for": "Pan sauces, vinaigrettes, omelets"},
        {"missing": "Fresh Herbs (1 tbsp chopped)", "substitute": "1 tsp dried herbs (rub between palms to wake oils) — except basil/cilantro/parsley which do not sub well dried", "ratio": "3 fresh : 1 dried", "best_for": "Soups, braises, marinades (oregano, thyme, rosemary, sage)"},
        {"missing": "Fresh Garlic (1 clove)", "substitute": "1/8 tsp garlic powder or 1/2 tsp minced jarred garlic", "ratio": "1 clove : 1/8 tsp", "best_for": "Dry rubs, soups, marinades"},
        {"missing": "Cornstarch (1 tbsp thickener)", "substitute": "2 tbsp all-purpose flour OR 1 tbsp arrowroot/potato starch (mix cold slurry first)", "ratio": "1 : 2 (flour)", "best_for": "Stir-fry glazes, gravies, pie fillings"},
        {"missing": "Lemon Zest (1 tsp)", "substitute": "1/2 tsp bottled lemon extract OR 2 tbsp fresh juice + reduce other liquid", "ratio": "varies", "best_for": "Baking and bright finishes"},
        {"missing": "Tahini (1 tbsp)", "substitute": "1 tbsp unsweetened smooth peanut/almond butter + 1/2 tsp toasted sesame oil", "ratio": "1 : 1", "best_for": "Hummus, dressings, noodle sauces"},
    ],
    "ratios": [
        {"name": "Classic Vinaigrette", "ratio": "3 parts Oil : 1 part Acid", "example": "6 tbsp olive oil, 2 tbsp vinegar/lemon, 1 tsp Dijon mustard, 1 minced shallot, S&P", "notes": "Mustard binds oil and acid effortlessly."},
        {"name": "Basic Roux (Sauce Thickener)", "ratio": "1 part Butter : 1 part Flour (by weight)", "example": "2 tbsp butter + 2 tbsp flour per 1 cup milk for medium béchamel", "notes": "Simmer 2 full minutes after adding milk so flour cooks out."},
        {"name": "Pasta Water Salinity", "ratio": "1 tbsp Diamond Crystal Kosher Salt per 4 quarts water", "example": "1–1.5% salinity (pleasantly seasoned, not ocean-brine)", "notes": "Reserve 1 cup before draining for silky emulsified sauces."},
        {"name": "Equilibrium Dry / Wet Brine", "ratio": "1.5%–2% Salt by Meat Weight", "example": "~15–20g salt per 1 kg (or ~1/2 tsp Diamond Crystal kosher per lb)", "notes": "Wait at least 4 hours (up to 24h for roasts/poultry)."},
        {"name": "Mirepoix Aromatic Base", "ratio": "2 parts Onion : 1 part Carrot : 1 part Celery", "example": "2 cups diced onion, 1 cup carrot, 1 cup celery", "notes": "Cajun Holy Trinity swaps carrot for green bell pepper."},
        {"name": "1-2-3 Shortcrust / Pie Dough", "ratio": "1 part Sugar (optional) : 2 parts Butter : 3 parts Flour (by weight)", "example": "225g cold butter, 340g flour, ice water just to hold", "notes": "Keep pea-sized butter chunks for flaky steam pockets."},
        {"name": "Crêpes Batter", "ratio": "1 part Flour : 2 parts Milk : 1 part Eggs (plus melted butter)", "example": "1 cup flour, 2 eggs, 1.5 cups milk, 2 tbsp melted butter", "notes": "Rest 30 minutes so flour hydrates cleanly."},
        {"name": "Long-Grain White Rice", "ratio": "1 cup Rice : 1.25–1.5 cups Water (+ tiny evaporation allowance)", "example": "Rinse until mostly clear, simmer covered 15 min, rest covered 10 min", "notes": "Use 1:1.25 in sealed pots, 1:1.5 if pot lid vents steam."},
        {"name": "3-2-1 Savory Rub / Marinade", "ratio": "3 Sweet : 2 Savory/Salty : 1 Spice/Acid", "example": "3 tbsp brown sugar, 2 tbsp kosher salt, 1 tbsp paprika + pepper", "notes": "Great template for pork shoulder and ribs."},
        {"name": "Pickling Brine (Quick Refrigerator)", "ratio": "1 part Vinegar : 1 part Water + 5% Salt + 5% Sugar", "example": "1 cup vinegar, 1 cup water, 1 tbsp kosher salt, 1 tbsp sugar", "notes": "Ready in 30 minutes; keeps 3 weeks chilled."},
    ],
    "conversions": [
        {"measure": "1 Tablespoon (tbsp)", "equivalent": "3 teaspoons · 15 ml · 1/2 fl oz", "grams": "~15g water / 14g butter", "note": ""},
        {"measure": "1/4 Cup", "equivalent": "4 tablespoons · 60 ml · 2 fl oz", "grams": "~57g butter / 30g AP flour", "note": ""},
        {"measure": "1/3 Cup", "equivalent": "5 tbsp + 1 tsp · 80 ml", "grams": "~40g AP flour / 66g sugar", "note": ""},
        {"measure": "1/2 Cup", "equivalent": "8 tablespoons · 120 ml · 4 fl oz", "grams": "113g (1 stick) butter", "note": ""},
        {"measure": "1 Cup All-Purpose Flour", "equivalent": "16 tablespoons · 240 ml", "grams": "120g–125g (spoon & level)", "note": "Scooping directly packs up to 155g!"},
        {"measure": "1 Cup Granulated Sugar", "equivalent": "16 tablespoons · 240 ml", "grams": "200g", "note": ""},
        {"measure": "1 Cup Packed Brown Sugar", "equivalent": "16 tablespoons · 240 ml", "grams": "213g", "note": ""},
        {"measure": "1 Cup Honey / Maple Syrup", "equivalent": "16 tablespoons · 240 ml", "grams": "340g honey · 312g maple", "note": "Spray cup with oil first so sticky syrup slides out."},
        {"measure": "1 Cup Oats (Rolled)", "equivalent": "240 ml", "grams": "90g", "note": ""},
        {"measure": "1 Stick US Butter", "equivalent": "8 tablespoons · 1/2 cup · 4 oz", "grams": "113g", "note": ""},
        {"measure": "Kosher Salt Conversion (!)", "equivalent": "1 tsp Table Salt ≈ 1.25 tsp Morton Kosher ≈ 2 tsp Diamond Crystal Kosher", "grams": "6g per 2 tsp Diamond / 1 tsp Table", "note": "CRITICAL: Diamond Crystal is half as dense by volume as fine table salt."},
        {"measure": "Oven Gas / Celsius Quick Ref", "equivalent": "325°F = 165°C · 350°F = 175°C · 375°F = 190°C · 400°F = 205°C · 425°F = 220°C · 450°F = 230°C", "grams": "Convection: drop -25°F", "note": ""},
    ],
    "rescues": [
        {"problem": "Soup or Sauce Is Too Salty", "diagnosis": "Concentrated reduction or accidentally salted twice.", "immediate_fix": "Dilute with unsalted stock/water, swirl in heavy cream/unsalted butter, or add a splash of lemon juice/vinegar (acid distracts salt receptors). Raw potato only absorbs salted broth — remove both potato AND liquid."},
        {"problem": "Dish Tastes 'Flat' or Missing Something", "diagnosis": "Usually missing bright acidity or back-end umami, not more herbs.", "immediate_fix": "Test 1 tsp of acid in a spoonful (lemon, cider/sherry vinegar, wine) OR stir in a dash of soy sauce, miso, Worcestershire, anchovy paste, or grated Parmesan."},
        {"problem": "Pan Sauce / Hollandaise / Vinaigrette Split & Looks Greasy", "diagnosis": "Heat too high or fat added faster than emulsifier could coat droplets.", "immediate_fix": "Kill heat immediately. Whisk 1 tbsp cold water (or an ice cube / fresh yolk) in a warm bowl, then slowly stream the broken sauce into it."},
        {"problem": "Chili, Curry, or Stir-Fry Is Way Too Spicy", "diagnosis": "Capsaicin is fat- and sugar-soluble (water won't tame it).", "immediate_fix": "Stir in dairy (heavy cream, yogurt, sour cream, butter), coconut milk, a spoonful of peanut butter, plus a hint of honey and lime."},
        {"problem": "Sauce Is Too Thin / Watery Near Serving", "diagnosis": "Short simmer time or excess veg moisture.", "immediate_fix": "Pull solids to a warm plate and boil sauce alone for 3 minutes; OR whisk a 1:1 cold water + cornstarch slurry (1 tsp starch per cup) and simmer 60 seconds."},
        {"problem": "Roux / Gravy Has Flour Lumps", "diagnosis": "Liquid hit hot roux too fast or without whisking.", "immediate_fix": "Strain through a fine mesh sieve or blitz 5 seconds with an immersion blender."},
        {"problem": "Roasted Veggies Steamed Soggy Instead of Crispy", "diagnosis": "Pan crowded below 400°F or oiled/salted too heavily before heat.", "immediate_fix": "Spread onto two hot sheet pans with space between every piece and broil 3–4 minutes at the top rack."},
        {"problem": "Garlic Burned Bitter in the Pan", "diagnosis": "Dropped garlic into high-heat oil meant for meat searing.", "immediate_fix": "DO NOT try to mask burnt garlic — wipe pan clean and restart garlic over medium-low heat in 60 seconds."},
    ],
}


def invalidate_chef_video_cache(conn: Optional[sqlite3.Connection] = None) -> None:
    with _CHEF_YT_LOCK:
        _CHEF_YT_CACHE["ts"] = None
        _CHEF_YT_CACHE["videos"] = None
    if conn is not None:
        try:
            conn.execute("DELETE FROM chef_settings WHERE key = ?", (_CHEF_VIDEO_DB_CACHE_KEY,))
            conn.commit()
        except Exception:
            pass


def _load_persisted_video_cache(conn: sqlite3.Connection) -> Tuple[Optional[datetime], Optional[List[Dict[str, Any]]]]:
    try:
        row = conn.execute(
            "SELECT value FROM chef_settings WHERE key = ?",
            (_CHEF_VIDEO_DB_CACHE_KEY,),
        ).fetchone()
    except Exception:
        return None, None
    if not row or not row["value"]:
        return None, None
    try:
        payload = json.loads(row["value"])
        ts_raw = str(payload.get("ts") or "")
        vids = payload.get("videos")
        if not ts_raw or not isinstance(vids, list):
            return None, None
        dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, [dict(v) for v in vids if isinstance(v, dict)]
    except Exception:
        return None, None


def _save_persisted_video_cache(
    conn: sqlite3.Connection,
    ts_dt: datetime,
    videos: List[Dict[str, Any]],
) -> None:
    try:
        payload = {
            "ts": ts_dt.isoformat(),
            "videos": [dict(v) for v in videos[:240]],
        }
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES (?, ?)",
            (_CHEF_VIDEO_DB_CACHE_KEY, json.dumps(payload)),
        )
        conn.commit()
    except Exception:
        pass


def _slugify(text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return clean or "guide"


def validate_youtube_video_url(raw_url: str) -> str:
    raw = (raw_url or "").strip()
    if not raw:
        return ""
    vid = stocks_yt.extract_video_id(raw)
    if not vid:
        raise ValueError(f"Please provide a valid YouTube video URL or 11-character video ID (got '{raw}').")
    return f"https://www.youtube.com/watch?v={vid}"


def list_chef_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT channel_id, name, handle, style, description, added_at
        FROM chef_youtube_channels
        ORDER BY added_at ASC, name ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def add_chef_channel(
    conn: sqlite3.Connection,
    channel_input: str,
    style: str = "General",
    description: str = "",
) -> Dict[str, Any]:
    cid, name, handle = stocks_yt.resolve_youtube_channel(channel_input)
    clean_style = (style or "General").strip() or "General"
    clean_desc = (description or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO chef_youtube_channels (channel_id, name, handle, style, description, added_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(channel_id) DO UPDATE SET
            name = excluded.name,
            handle = COALESCE(excluded.handle, chef_youtube_channels.handle),
            style = excluded.style,
            description = CASE WHEN excluded.description != '' THEN excluded.description ELSE chef_youtube_channels.description END
        """,
        (cid, name, handle or "", clean_style, clean_desc, now_iso),
    )
    conn.commit()
    invalidate_chef_video_cache(conn)
    row = conn.execute(
        "SELECT channel_id, name, handle, style, description, added_at FROM chef_youtube_channels WHERE channel_id = ?",
        (cid,),
    ).fetchone()
    return dict(row)  # type: ignore[arg-type]


def delete_chef_channel(conn: sqlite3.Connection, channel_id: str) -> bool:
    cur = conn.execute("DELETE FROM chef_youtube_channels WHERE channel_id = ?", (channel_id,))
    conn.commit()
    invalidate_chef_video_cache(conn)
    return cur.rowcount > 0


def _fetch_chef_channel_videos(channel: Dict[str, Any]) -> Tuple[str, Optional[str], Optional[str], List[Dict[str, Any]]]:
    """Fetch RSS feed for one channel without touching SQLite (thread-safe).

    Returns (original_channel_id, healed_channel_id_or_None, healed_name_or_None, videos).
    """
    cid = str(channel.get("channel_id") or "").strip()
    name = str(channel.get("name") or cid)
    handle = str(channel.get("handle") or "").strip()
    style = str(channel.get("style") or "General").strip() or "General"

    def _pull(target_cid: str, target_name: str) -> Tuple[int, List[Dict[str, Any]]]:
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={target_cid}"
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=10)
            if resp.status_code == 200 and resp.text:
                parsed = stocks_yt.parse_youtube_atom(
                    resp.text,
                    channel_id=target_cid,
                    channel_name=target_name,
                    category=style,
                )
                for v in parsed:
                    v["style"] = style
                return resp.status_code, parsed
            return resp.status_code, []
        except Exception:
            return 0, []

    status, videos = _pull(cid, name)
    if status == 200 and videos:
        return cid, None, None, videos

    # Self-healing fallback: resolve via @handle if stored channel_id returned non-200 or empty
    if status != 200 and handle:
        try:
            healed_cid, healed_name, _ = stocks_yt.resolve_youtube_channel(handle)
            if healed_cid and healed_cid != cid:
                status2, videos2 = _pull(healed_cid, healed_name or name)
                if status2 == 200:
                    return cid, healed_cid, (healed_name or name), videos2
        except Exception:
            pass

    return cid, None, None, videos


def _recipe_video_lookup(conn: sqlite3.Connection) -> Dict[str, int]:
    """Map YouTube 11-char video_id -> linked recipe id in chef_recipes."""
    rows = conn.execute(
        """
        SELECT id, video_url, source_url
        FROM chef_recipes
        WHERE (video_url IS NOT NULL AND video_url != '')
           OR source_type = 'youtube'
           OR source_url LIKE '%youtu%'
        ORDER BY id DESC
        """
    ).fetchall()
    mapping: Dict[str, int] = {}
    for r in rows:
        vid = stocks_yt.extract_video_id(str(r["video_url"] or "")) or stocks_yt.extract_video_id(str(r["source_url"] or ""))
        if vid and vid not in mapping:
            mapping[vid] = int(r["id"])
    return mapping


def _row_to_saved_video(row: sqlite3.Row, recipe_lookup: Dict[str, int]) -> Dict[str, Any]:
    vid = str(row["video_id"])
    linked_rid = int(row["recipe_id"]) if row["recipe_id"] is not None else recipe_lookup.get(vid)
    return {
        "video_id": vid,
        "title": str(row["title"] or ""),
        "channel_id": str(row["channel_id"] or ""),
        "channel_name": str(row["channel_name"] or ""),
        "style": str(row["style"] or "General"),
        "thumbnail_url": str(row["thumbnail_url"] or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
        "video_url": str(row["video_url"] or f"https://www.youtube.com/watch?v={vid}"),
        "published_at": str(row["published_at"] or row["saved_at"] or ""),
        "description": "",
        "is_saved": True,
        "saved_notes": str(row["notes"] or ""),
        "linked_recipe_id": linked_rid,
    }


def list_saved_videos(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    recipe_lookup = _recipe_video_lookup(conn)
    rows = conn.execute(
        "SELECT * FROM chef_saved_videos ORDER BY saved_at DESC"
    ).fetchall()
    return [_row_to_saved_video(r, recipe_lookup) for r in rows]


def save_video_bookmark(
    conn: sqlite3.Connection,
    *,
    video_url: str,
    title: str = "",
    channel_name: str = "",
    channel_id: str = "",
    style: str = "General",
    thumbnail_url: str = "",
    published_at: str = "",
    notes: str = "",
    recipe_id: Optional[int] = None,
) -> Dict[str, Any]:
    vid = stocks_yt.extract_video_id(video_url)
    if not vid:
        raise ValueError(f"Invalid YouTube URL or video ID: '{video_url}'")
    clean_url = f"https://www.youtube.com/watch?v={vid}"
    clean_title = (title or "").strip()
    clean_ch = (channel_name or "").strip()
    clean_thumb = (thumbnail_url or "").strip()
    if not clean_title:
        meta = stocks_yt._fetch_video_oembed(vid)
        clean_title = str(meta.get("title") or f"YouTube Video {vid}")
        if not clean_ch:
            clean_ch = str(meta.get("channel_name") or "YouTube")
        if not clean_thumb:
            clean_thumb = str(meta.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
    if not clean_thumb:
        clean_thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO chef_saved_videos (
            video_id, title, channel_id, channel_name, style,
            thumbnail_url, video_url, published_at, notes, recipe_id, saved_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            title = CASE WHEN excluded.title != '' THEN excluded.title ELSE chef_saved_videos.title END,
            channel_id = CASE WHEN excluded.channel_id != '' THEN excluded.channel_id ELSE chef_saved_videos.channel_id END,
            channel_name = CASE WHEN excluded.channel_name != '' THEN excluded.channel_name ELSE chef_saved_videos.channel_name END,
            style = CASE WHEN excluded.style != '' THEN excluded.style ELSE chef_saved_videos.style END,
            thumbnail_url = CASE WHEN excluded.thumbnail_url != '' THEN excluded.thumbnail_url ELSE chef_saved_videos.thumbnail_url END,
            video_url = excluded.video_url,
            published_at = CASE WHEN excluded.published_at != '' THEN excluded.published_at ELSE chef_saved_videos.published_at END,
            notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE chef_saved_videos.notes END,
            recipe_id = COALESCE(excluded.recipe_id, chef_saved_videos.recipe_id)
        """,
        (
            vid,
            clean_title,
            (channel_id or "").strip(),
            clean_ch or "YouTube",
            (style or "General").strip() or "General",
            clean_thumb,
            clean_url,
            (published_at or "").strip(),
            (notes or "").strip(),
            recipe_id,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM chef_saved_videos WHERE video_id = ?", (vid,)).fetchone()
    return _row_to_saved_video(row, _recipe_video_lookup(conn))  # type: ignore[arg-type]


def delete_saved_video(conn: sqlite3.Connection, video_id: str) -> bool:
    vid = stocks_yt.extract_video_id(video_id) or (video_id or "").strip()
    cur = conn.execute("DELETE FROM chef_saved_videos WHERE video_id = ?", (vid,))
    conn.commit()
    return cur.rowcount > 0


def get_chef_video_feed(
    conn: sqlite3.Connection,
    *,
    style: str = "all",
    channel_id: str = "all",
    q: str = "",
    saved_only: bool = False,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    channels = list_chef_channels(conn)
    saved_rows = conn.execute("SELECT * FROM chef_saved_videos ORDER BY saved_at DESC").fetchall()
    saved_map = {str(r["video_id"]): dict(r) for r in saved_rows}
    recipe_lookup = _recipe_video_lookup(conn)
    styles = sorted({str(ch.get("style") or "General") for ch in channels})

    now = datetime.now(timezone.utc)
    raw_videos: Optional[List[Dict[str, Any]]] = None
    stale_fallback: Optional[List[Dict[str, Any]]] = None
    if not saved_only:
        with _CHEF_YT_LOCK:
            ts = _CHEF_YT_CACHE.get("ts")
            cached = _CHEF_YT_CACHE.get("videos")
            if (
                not force_refresh
                and cached is not None
                and ts is not None
                and (now - ts).total_seconds() < CHEF_VIDEO_CACHE_TTL_SECONDS
            ):
                raw_videos = [dict(v) for v in cached]

        if raw_videos is None and not force_refresh:
            persisted_ts, persisted_vids = _load_persisted_video_cache(conn)
            if persisted_ts is not None and persisted_vids is not None:
                if (now - persisted_ts).total_seconds() < CHEF_VIDEO_CACHE_TTL_SECONDS:
                    raw_videos = persisted_vids
                    with _CHEF_YT_LOCK:
                        _CHEF_YT_CACHE["ts"] = persisted_ts
                        _CHEF_YT_CACHE["videos"] = [dict(v) for v in persisted_vids]
                elif persisted_vids:
                    stale_fallback = persisted_vids

        if raw_videos is None:
            collected: List[Dict[str, Any]] = []
            healed_updates: List[Tuple[str, str, str]] = []
            if channels:
                with ThreadPoolExecutor(max_workers=min(8, len(channels))) as pool:
                    futures = [pool.submit(_fetch_chef_channel_videos, ch) for ch in channels]
                    for fut in as_completed(futures):
                        orig_cid, new_cid, new_name, vids = fut.result()
                        if new_cid and new_cid != orig_cid:
                            healed_updates.append((orig_cid, new_cid, new_name or orig_cid))
                        collected.extend(vids)

            # Persist any self-healed channel IDs safely on the main thread
            if healed_updates:
                for orig_cid, new_cid, new_name in healed_updates:
                    existing_target = conn.execute(
                        "SELECT channel_id FROM chef_youtube_channels WHERE channel_id = ?",
                        (new_cid,),
                    ).fetchone()
                    if existing_target is None:
                        conn.execute(
                            "UPDATE chef_youtube_channels SET channel_id = ?, name = ? WHERE channel_id = ?",
                            (new_cid, new_name, orig_cid),
                        )
                conn.commit()
                channels = list_chef_channels(conn)

            # Deduplicate & sort newest first
            seen_ids: set[str] = set()
            deduped: List[Dict[str, Any]] = []
            for v in sorted(collected, key=lambda x: str(x.get("published_at") or ""), reverse=True):
                vid = str(v.get("video_id") or "")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                deduped.append(v)

            if deduped:
                raw_videos = deduped
                with _CHEF_YT_LOCK:
                    _CHEF_YT_CACHE["ts"] = now
                    _CHEF_YT_CACHE["videos"] = [dict(v) for v in deduped]
                _save_persisted_video_cache(conn, now, deduped)
            elif stale_fallback and not force_refresh:
                raw_videos = stale_fallback
            else:
                raw_videos = deduped
                if not channels:
                    with _CHEF_YT_LOCK:
                        _CHEF_YT_CACHE["ts"] = now
                        _CHEF_YT_CACHE["videos"] = []
    else:
        raw_videos = [_row_to_saved_video(r, recipe_lookup) for r in saved_rows]

    # Enrich & filter
    style_filter = (style or "all").strip().lower()
    channel_filter = (channel_id or "all").strip()
    q_low = (q or "").strip().lower()

    out_videos: List[Dict[str, Any]] = []
    for v in raw_videos:
        vid = str(v.get("video_id") or "")
        saved_entry = saved_map.get(vid)
        v_style = str(v.get("style") or v.get("category") or "General")
        v_cid = str(v.get("channel_id") or "")
        if style_filter and style_filter != "all" and v_style.lower() != style_filter:
            continue
        if channel_filter and channel_filter != "all" and v_cid != channel_filter:
            continue
        if q_low:
            hay = f"{v.get('title', '')} {v.get('channel_name', '')} {v.get('description', '')} {v_style}".lower()
            if q_low not in hay:
                continue

        linked_rid = recipe_lookup.get(vid)
        if linked_rid is None and saved_entry and saved_entry.get("recipe_id") is not None:
            linked_rid = int(saved_entry["recipe_id"])

        out_videos.append(
            {
                "video_id": vid,
                "title": str(v.get("title") or ""),
                "channel_id": v_cid,
                "channel_name": str(v.get("channel_name") or ""),
                "style": v_style,
                "thumbnail_url": str(v.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
                "video_url": str(v.get("video_url") or f"https://www.youtube.com/watch?v={vid}"),
                "published_at": str(v.get("published_at") or ""),
                "description": str(v.get("description") or ""),
                "is_saved": bool(saved_entry),
                "saved_notes": str(saved_entry.get("notes") or "") if saved_entry else "",
                "linked_recipe_id": linked_rid,
            }
        )

    return {
        "channels": channels,
        "styles": styles,
        "videos": out_videos,
        "saved_count": len(saved_rows),
        "fetched_at": now.isoformat(),
    }


def extract_and_save_recipe_from_video(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    *,
    video_url: str,
    auto_save: bool = True,
    style: str = "General",
) -> Dict[str, Any]:
    from .db import create_recipe

    vid = stocks_yt.extract_video_id(video_url)
    if not vid:
        raise ValueError(f"Invalid YouTube URL or video ID: '{video_url}'")
    draft = import_recipe_from_youtube(core_conn, chef_conn, video_url)
    saved_recipe: Optional[Dict[str, Any]] = None
    if auto_save:
        saved_recipe = create_recipe(chef_conn, draft)
        try:
            save_video_bookmark(
                chef_conn,
                video_url=f"https://www.youtube.com/watch?v={vid}",
                title=str(draft.get("title") or ""),
                channel_name=str(draft.get("subtitle") or "").replace("Imported from ", ""),
                style=style,
                thumbnail_url=str(draft.get("image_url") or ""),
                recipe_id=int(saved_recipe["id"]),
            )
        except Exception:
            pass
    return {
        "recipe": saved_recipe,
        "draft": draft,
        "video_id": vid,
    }


# ---------------------------------------------------------------------------
# Technique & How-To Guides
# ---------------------------------------------------------------------------


def _row_to_guide(row: sqlite3.Row) -> Dict[str, Any]:
    def _loads(raw: Optional[str]) -> List[Any]:
        if not raw:
            return []
        try:
            val = json.loads(raw)
            return val if isinstance(val, list) else []
        except Exception:
            return []

    return {
        "id": int(row["id"]),
        "slug": str(row["slug"]),
        "title": str(row["title"]),
        "track": str(row["track"] or "Heat & Methods"),
        "difficulty": str(row["difficulty"] or "Foundation"),
        "read_minutes": int(row["read_minutes"] or 4),
        "summary": str(row["summary"] or ""),
        "why_it_works": str(row["why_it_works"] or ""),
        "steps": _loads(row["steps_json"]),
        "mistakes": _loads(row["mistakes_json"]),
        "keywords": [str(k) for k in _loads(row["keywords_json"]) if str(k).strip()],
        "video_url": str(row["video_url"] or ""),
        "video_title": str(row["video_title"] or ""),
        "favorite": bool(row["favorite"]),
        "is_custom": bool(row["is_custom"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_guides(
    conn: sqlite3.Connection,
    *,
    track: str = "all",
    q: str = "",
    favorite_only: bool = False,
) -> List[Dict[str, Any]]:
    where: List[str] = []
    params: List[Any] = []
    clean_track = (track or "all").strip()
    if clean_track and clean_track.lower() != "all":
        where.append("LOWER(track) = LOWER(?)")
        params.append(clean_track)
    if favorite_only:
        where.append("favorite = 1")
    clean_q = (q or "").strip().lower()
    if clean_q:
        like = f"%{clean_q}%"
        where.append(
            "(LOWER(title) LIKE ? OR LOWER(summary) LIKE ? OR LOWER(why_it_works) LIKE ? OR LOWER(keywords_json) LIKE ? OR LOWER(track) LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    sql = "SELECT * FROM chef_guides"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY favorite DESC, is_custom DESC, id ASC"
    rows = conn.execute(sql, tuple(params)).fetchall()
    return [_row_to_guide(r) for r in rows]


def get_guide(conn: sqlite3.Connection, guide_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_guides WHERE id = ?", (guide_id,)).fetchone()
    return _row_to_guide(row) if row else None


def _unique_guide_slug(conn: sqlite3.Connection, title: str, exclude_id: Optional[int] = None) -> str:
    base = _slugify(title)[:64]
    candidate = base
    suffix = 2
    while True:
        row = conn.execute("SELECT id FROM chef_guides WHERE slug = ?", (candidate,)).fetchone()
        if row is None or (exclude_id is not None and int(row["id"]) == exclude_id):
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def create_guide(
    conn: sqlite3.Connection,
    payload: Dict[str, Any],
    *,
    is_custom: bool = True,
) -> Dict[str, Any]:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Guide title is required.")
    video_url = validate_youtube_video_url(str(payload.get("video_url") or ""))
    slug = str(payload.get("slug") or "").strip() or _unique_guide_slug(conn, title)
    if conn.execute("SELECT id FROM chef_guides WHERE slug = ?", (slug,)).fetchone() is not None:
        slug = _unique_guide_slug(conn, slug)

    now_iso = datetime.now(timezone.utc).isoformat()
    steps = [
        {
            "step_num": int(st.get("step_num") or idx),
            "title": str(st.get("title") or f"Step {idx}").strip(),
            "detail": str(st.get("detail") or "").strip(),
            "sensory_cue": str(st.get("sensory_cue") or "").strip(),
        }
        for idx, st in enumerate(payload.get("steps") or [], 1)
        if isinstance(st, dict) and (st.get("detail") or st.get("title"))
    ]
    mistakes = [
        {
            "mistake": str(m.get("mistake") or "").strip(),
            "fix": str(m.get("fix") or "").strip(),
        }
        for m in (payload.get("mistakes") or [])
        if isinstance(m, dict) and (m.get("mistake") or m.get("fix"))
    ]
    keywords = [
        str(k).strip().lower()
        for k in (payload.get("keywords") or [])
        if str(k).strip()
    ][:16]

    cur = conn.execute(
        """
        INSERT INTO chef_guides (
            slug, title, track, difficulty, read_minutes, summary, why_it_works,
            steps_json, mistakes_json, keywords_json, video_url, video_title,
            favorite, is_custom, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            slug,
            title,
            str(payload.get("track") or "Heat & Methods").strip() or "Heat & Methods",
            str(payload.get("difficulty") or "Foundation").strip() or "Foundation",
            max(1, int(payload.get("read_minutes") or 4)),
            str(payload.get("summary") or "").strip(),
            str(payload.get("why_it_works") or "").strip(),
            json.dumps(steps),
            json.dumps(mistakes),
            json.dumps(keywords),
            video_url,
            str(payload.get("video_title") or "").strip(),
            1 if payload.get("favorite") else 0,
            1 if is_custom else 0,
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    return get_guide(conn, int(cur.lastrowid))  # type: ignore[return-value]


def update_guide(conn: sqlite3.Connection, guide_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = get_guide(conn, guide_id)
    if existing is None:
        return None
    merged = {**existing}
    for k, v in updates.items():
        if v is not None:
            merged[k] = v

    video_url = validate_youtube_video_url(str(merged.get("video_url") or ""))
    steps = [
        {
            "step_num": int(st.get("step_num") or idx),
            "title": str(st.get("title") or f"Step {idx}").strip(),
            "detail": str(st.get("detail") or "").strip(),
            "sensory_cue": str(st.get("sensory_cue") or "").strip(),
        }
        for idx, st in enumerate(merged.get("steps") or [], 1)
        if isinstance(st, dict) and (st.get("detail") or st.get("title"))
    ]
    mistakes = [
        {
            "mistake": str(m.get("mistake") or "").strip(),
            "fix": str(m.get("fix") or "").strip(),
        }
        for m in (merged.get("mistakes") or [])
        if isinstance(m, dict) and (m.get("mistake") or m.get("fix"))
    ]
    keywords = [str(k).strip().lower() for k in (merged.get("keywords") or []) if str(k).strip()][:16]
    now_iso = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        UPDATE chef_guides SET
            title = ?, track = ?, difficulty = ?, read_minutes = ?,
            summary = ?, why_it_works = ?, steps_json = ?, mistakes_json = ?,
            keywords_json = ?, video_url = ?, video_title = ?, favorite = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            str(merged.get("title") or existing["title"]).strip() or existing["title"],
            str(merged.get("track") or existing["track"]).strip() or "Heat & Methods",
            str(merged.get("difficulty") or existing["difficulty"]).strip() or "Foundation",
            max(1, int(merged.get("read_minutes") or 4)),
            str(merged.get("summary") or "").strip(),
            str(merged.get("why_it_works") or "").strip(),
            json.dumps(steps),
            json.dumps(mistakes),
            json.dumps(keywords),
            video_url,
            str(merged.get("video_title") or "").strip(),
            1 if merged.get("favorite") else 0,
            now_iso,
            guide_id,
        ),
    )
    conn.commit()
    return get_guide(conn, guide_id)


def delete_guide(conn: sqlite3.Connection, guide_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_guides WHERE id = ?", (guide_id,))
    conn.commit()
    return cur.rowcount > 0


def generate_guide_with_ai(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    *,
    topic: str,
    track: str = "",
    video_url: str = "",
) -> Dict[str, Any]:
    clean_topic = (topic or "").strip()
    if not clean_topic:
        raise ValueError("Guide topic is required.")
    clean_video_url = validate_youtube_video_url(video_url) if (video_url or "").strip() else ""
    track_list = ", ".join(f'"{t}"' for t in VALID_GUIDE_TRACKS)
    prompt = (
        "You are a culinary instructor writing a crisp, actionable Kitchen School technique guide.\n"
        f"Topic: {clean_topic}\n"
        + (f"Requested Track: {track}\n" if track.strip() else "")
        + "\nReturn a valid JSON object with these exact keys:\n"
        '- "title": crisp guide title\n'
        f'- "track": one of [{track_list}]\n'
        '- "difficulty": one of "Foundation", "Intermediate", "Advanced"\n'
        '- "read_minutes": integer (2 to 8)\n'
        '- "summary": 1-2 sentence practical takeaway\n'
        '- "why_it_works": concise culinary food-science explanation (1-3 sentences)\n'
        '- "steps": array of 3-5 objects {"step_num": int, "title": str, "detail": str, "sensory_cue": str}\n'
        '- "mistakes": array of 2-3 objects {"mistake": str, "fix": str}\n'
        '- "keywords": array of 3-8 short lowercase recipe-step trigger words or phrases (e.g. ["temper", "curdle"])\n'
    )
    parsed, _model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.35, timeout=75)
    payload = {
        "title": parsed.get("title") or clean_topic,
        "track": parsed.get("track") or track or "Heat & Methods",
        "difficulty": parsed.get("difficulty") or "Foundation",
        "read_minutes": parsed.get("read_minutes") or 4,
        "summary": parsed.get("summary") or "",
        "why_it_works": parsed.get("why_it_works") or "",
        "steps": parsed.get("steps") or [],
        "mistakes": parsed.get("mistakes") or [],
        "keywords": parsed.get("keywords") or [clean_topic.lower()],
        "video_url": clean_video_url,
        "video_title": "",
    }
    return create_guide(chef_conn, payload, is_custom=True)


def get_kitchen_reference() -> Dict[str, Any]:
    return KITCHEN_REFERENCE_DATA
