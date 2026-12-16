from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import uuid

from bs4 import BeautifulSoup
from PIL import Image
import requests

from .database import get_core_settings
from .llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_json,
    call_gemini_multimodal_json,
    call_local_loaded_json,
    call_local_vision_json,
    get_last_llm_model_used,
    require_gemini_key,
)
from .url_safety import validate_outbound_url

ALLOWED_CURATED_APPS = {"watchroom", "chef", "sidequest"}
VALID_USER_STATUSES = {"", "done", "queued", "skip"}

_STOPWORDS = {
    "the",
    "and",
    "with",
    "style",
    "classic",
    "homemade",
    "best",
    "easy",
    "quick",
    "pan",
    "roasted",
    "grilled",
    "baked",
    "slow",
    "a",
    "an",
    "of",
    "in",
    "on",
    "to",
    "for",
}

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WS_RE = re.compile(r"\s+")
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.I)

# Built-in Starter Packs
# Each tuple: (rank, title, year_or_time, category, sub_type, score, platform_or_ingredients, note)
_VC_52_BEST_TV_ITEMS: List[Tuple[int, str, str, str, str, float, str, str]] = [
    (1, "Breaking Bad", "2008", "AMC", "tv", 93.8, "netflix", "High school chemistry teacher turns meth kingpin in Albuquerque."),
    (2, "The Sopranos", "1999", "HBO", "tv", 93.4, "max", "New Jersey mob boss balances family life and therapy."),
    (3, "The Wire", "2002", "HBO", "tv", 93.2, "max", "Baltimore's drug trade, docks, politics, schools, and press."),
    (4, "Band of Brothers", "2001", "HBO", "tv", 93.0, "max", "WWII chronicle of Easy Company from D-Day to V-E Day."),
    (5, "Better Call Saul", "2015", "AMC", "tv", 92.0, "netflix", "Jimmy McGill's slow transformation into criminal lawyer Saul Goodman."),
    (6, "Freaks and Geeks", "1999", "NBC", "tv", 91.8, "hulu", "Cult one-season 1980 Michigan high school coming-of-age classic."),
    (7, "Chernobyl", "2019", "HBO", "tv", 91.6, "max", "Harrowing five-part dramatization of the 1986 nuclear disaster."),
    (8, "Fleabag", "2016", "BBC / Prime", "tv", 90.8, "prime", "Razor-sharp London comedy-drama breaking the fourth wall."),
    (9, "Battlestar Galactica", "2004", "Syfy", "tv", 90.8, "prime", "Survivors flee Cylon annihilation aboard a crumbling warship."),
    (10, "Justified", "2010", "FX", "tv", 90.6, "hulu", "Deputy U.S. Marshal Raylan Givens returns to Harlan County, Kentucky."),
    (11, "The Shield", "2002", "FX", "tv", 90.4, "hulu", "Corrupt Strike Team detective Vic Mackey navigates Los Angeles."),
    (12, "Mad Men", "2007", "AMC", "tv", 90.0, "prime", "1960s Madison Avenue ad executives and Don Draper's double life."),
    (13, "The Americans", "2013", "FX", "tv", 89.8, "hulu", "Two Soviet KGB sleepers pose as a married suburban couple near D.C."),
    (14, "Succession", "2018", "HBO", "tv", 89.6, "max", "Roy siblings vie for control of global media empire Waystar Royco."),
    (15, "Deadwood", "2004", "HBO", "tv", 89.5, "max", "1870s South Dakota gold camp grows from lawless outpost to town."),
    (16, "Game of Thrones", "2011", "HBO", "tv", 89.4, "max", "Noble houses battle for the Iron Throne across Westeros."),
    (17, "True Detective (S1)", "2014", "HBO", "tv", 89.2, "max", "Two Louisiana detectives hunt a ritualistic killer across 17 years."),
    (18, "Fargo", "2014", "FX", "tv", 89.0, "hulu", "Coen-inspired Midwest crime anthology of ordinary folks in chaos."),
    (19, "Dark", "2017", "Netflix", "tv", 88.9, "netflix", "Mind-bending German time-loop mystery spanning four families."),
    (20, "Twin Peaks", "1990", "ABC", "tv", 88.8, "paramount", "FBI Agent Dale Cooper investigates Laura Palmer's surreal murder."),
    (21, "The Leftovers", "2014", "HBO", "tv", 88.6, "max", "Humanity grapples with grief after 2% of the world vanishes."),
    (22, "Atlanta", "2016", "FX", "tv", 88.5, "hulu", "Surreal comedy-drama following cousins in Atlanta's rap scene."),
    (23, "Arrested Development", "2003", "Fox", "tv", 88.4, "netflix", "Dysfunctional wealthy Bluth family after their patriarch is arrested."),
    (24, "Seinfeld", "1989", "NBC", "tv", 88.3, "netflix", "Iconic New York sitcom famously built around 'nothing'."),
    (25, "Mr. Robot", "2015", "USA", "tv", 88.2, "prime", "Cybersecurity vigilante hacker recruited to erase global debt."),
    (26, "Severance", "2022", "Apple TV+", "tv", 88.1, "appletv", "Lumon workers surgically split work memories from personal life."),
    (27, "The Bear", "2022", "FX / Hulu", "tv", 88.0, "hulu", "Fine-dining chef returns to save his late brother's sandwich shop."),
    (28, "Shogun", "2024", "FX / Hulu", "tv", 87.9, "hulu", "1600 feudal Japan political intrigue on the brink of civil war."),
    (29, "Curb Your Enthusiasm", "2000", "HBO", "tv", 87.8, "max", "Larry David's improvised cringe-comedy tour of Los Angeles etiquette."),
    (30, "Veep", "2012", "HBO", "tv", 87.7, "max", "Selina Meyer and her foul-mouthed D.C. staff chase relevance."),
    (31, "Six Feet Under", "2001", "HBO", "tv", 87.6, "max", "The Fisher family runs a Los Angeles funeral home amid personal loss."),
    (32, "Andor", "2022", "Disney+", "tv", 87.5, "disney", "Grounded espionage origin story of the Rebel Alliance."),
    (33, "Mindhunter", "2017", "Netflix", "tv", 87.4, "netflix", "1970s FBI agents pioneer criminal profiling with serial killers."),
    (34, "The Twilight Zone", "1959", "CBS", "tv", 87.3, "paramount", "Rod Serling's timeless anthology of sci-fi and moral parables."),
    (35, "30 Rock", "2006", "NBC", "tv", 87.1, "peacock", "Dense rapid-fire backstage sitcom at a live NYC sketch show."),
    (36, "Parks and Recreation", "2009", "NBC", "tv", 87.0, "peacock", "Optimistic Pawnee bureaucrat Leslie Knope rallies her eccentric team."),
    (37, "The Office (US)", "2005", "NBC", "tv", 86.9, "peacock", "Mockumentary of Scranton paper company Dunder Mifflin."),
    (38, "Slow Horses", "2022", "Apple TV+", "tv", 86.8, "appletv", "Gary Oldman leads MI5 rejects out of Slough House on real cases."),
    (39, "Barry", "2018", "HBO", "tv", 86.7, "max", "Midwestern hitman discovers acting class in Los Angeles."),
    (40, "Hannibal", "2013", "NBC", "tv", 86.6, "prime", "Stylized psychological cat-and-mouse between Will Graham and Lecter."),
    (41, "Halt and Catch Fire", "2014", "AMC", "tv", 86.5, "prime", "Underdog engineers race through the 1980s–90s PC and web revolutions."),
    (42, "The Last of Us", "2023", "HBO", "tv", 86.4, "max", "Joel and Ellie cross post-outbreak America."),
    (43, "Rome", "2005", "HBO", "tv", 86.3, "max", "Fall of the Roman Republic told through two soldiers and Caesar."),
    (44, "Boardwalk Empire", "2010", "HBO", "tv", 86.2, "max", "Prohibition-era Atlantic City ruled by Nucky Thompson."),
    (45, "Mare of Easttown", "2021", "HBO", "tv", 86.1, "max", "Small-town Pennsylvania detective investigates a local murder."),
    (46, "Stranger Things", "2016", "Netflix", "tv", 86.0, "netflix", "1980s Indiana kids confront the Upside Down."),
    (47, "The Queen's Gambit", "2020", "Netflix", "tv", 85.9, "netflix", "Orphan chess prodigy Beth Harmon climbs the Cold War circuit."),
    (48, "The Crown", "2016", "Netflix", "tv", 85.8, "netflix", "Decades-spanning portrait of Queen Elizabeth II's reign."),
    (49, "Ted Lasso", "2020", "Apple TV+", "tv", 85.7, "appletv", "Relentlessly upbeat American football coach takes over AFC Richmond."),
    (50, "Sherlock", "2010", "BBC", "tv", 85.6, "prime", "Modern-day London Holmes and Watson solve high-concept puzzles."),
    (51, "Peaky Blinders", "2013", "BBC", "tv", 85.5, "netflix", "Tommy Shelby builds a Birmingham crime syndicate post-WWI."),
    (52, "The Marvelous Mrs. Maisel", "2017", "Prime Video", "tv", 85.4, "prime", "1950s Upper West Side housewife reinvents herself in stand-up."),
]

_ESSENTIAL_FILMS_25_ITEMS: List[Tuple[int, str, str, str, str, float, str, str]] = [
    (1, "The Godfather", "1972", "Crime Drama", "movie", 96.5, "paramount", "Corleone crime family saga by Francis Ford Coppola."),
    (2, "The Shawshank Redemption", "1994", "Drama", "movie", 95.8, "max", "Hope and friendship inside Shawshank State Penitentiary."),
    (3, "Parasite", "2019", "Thriller", "movie", 95.4, "hulu", "Bong Joon-ho's razor-sharp class satire in Seoul."),
    (4, "Pulp Fiction", "1994", "Crime", "movie", 94.6, "max", "Interwoven Los Angeles underworld stories."),
    (5, "Goodfellas", "1990", "Crime Drama", "movie", 94.2, "max", "Henry Hill's rise and paranoia inside the Lucchese family."),
    (6, "Schindler's List", "1993", "History", "movie", 94.0, "peacock", "Spielberg's stark WWII portrait of moral courage."),
    (7, "12 Angry Men", "1957", "Drama", "movie", 93.8, "prime", "One dissenting juror turns a closed-room murder deliberation."),
    (8, "The Dark Knight", "2008", "Action", "movie", 93.5, "max", "Heath Ledger's Joker tests Gotham's soul."),
    (9, "No Country for Old Men", "2007", "Thriller", "movie", 93.0, "paramount", "Desert cartel briefcase pursued by relentless hitman Anton Chigurh."),
    (10, "There Will Be Blood", "2007", "Drama", "movie", 92.6, "paramount", "Daniel Plainview's obsessive oil boom empire."),
    (11, "Chinatown", "1974", "Noir", "movie", 92.4, "paramount", "L.A. private eye uncovers water conspiracy and family rot."),
    (12, "Heat", "1995", "Crime Thriller", "movie", 92.0, "hulu", "Al Pacino and Robert De Niro clash in precision L.A. heists."),
    (13, "Se7en", "1995", "Thriller", "movie", 91.6, "max", "Two detectives track a seven-deadly-sins serial killer."),
    (14, "City of God", "2002", "Crime Drama", "movie", 91.4, "paramount", "Two decades inside Rio's favelas."),
    (15, "Whiplash", "2014", "Drama", "movie", 91.1, "netflix", "Jazz drummer pushed past sanity by ruthless conductor Fletcher."),
    (16, "Arrival", "2016", "Sci-Fi", "movie", 90.8, "paramount", "Linguist decodes alien heptapod time perception."),
    (17, "Oppenheimer", "2023", "History", "movie", 90.5, "peacock", "Trinity test triumph and McCarthy-era fallout."),
    (18, "Dune: Part Two", "2024", "Sci-Fi", "movie", 90.2, "max", "Paul Atreides wages desert guerrilla war on Arrakis."),
    (19, "Blade Runner 2049", "2017", "Sci-Fi", "movie", 89.9, "max", "Replicant K uncovers a secret that upends human-synth society."),
    (20, "Zodiac", "2007", "Mystery", "movie", 89.6, "paramount", "Journalists and detectives consumed by the Bay Area Zodiac case."),
    (21, "Sicario", "2015", "Thriller", "movie", 89.3, "netflix", "Moral descent on a Juárez border cartel task force."),
    (22, "Casablanca", "1942", "Classic", "movie", 89.1, "max", "Rick Blaine's wartime café at the crossroads of exile."),
    (23, "2001: A Space Odyssey", "1968", "Sci-Fi", "movie", 88.9, "max", "Kubrick's monolith voyage with HAL 9000."),
    (24, "Everything Everywhere All at Once", "2022", "Sci-Fi Comedy", "movie", 88.5, "hulu", "Laundromat owner battles multiverse nihilism for her daughter."),
    (25, "Mad Max: Fury Road", "2015", "Action", "movie", 88.2, "max", "Two-hour desert War Rig chase of pure kinetic cinema."),
]

_ESSENTIAL_50_DISHES_ITEMS: List[Tuple[int, str, str, str, str, float, str, str]] = [
    (1, "Spaghetti Carbonara", "25m", "Italian", "dish", 96.0, "spaghetti,eggs,parmesan,pancetta,black pepper", "Silky Roman emulsion of egg yolk, pecorino/parmesan, and crisp cured pork."),
    (2, "Roast Chicken with Herbs & Pan Jus", "70m", "French", "dish", 95.4, "chicken,butter,garlic,lemon,thyme", "Crisp golden skin and deeply flavored pan drippings."),
    (3, "Reverse-Seared Ribeye Steak", "40m", "American", "dish", 95.0, "steak,butter,garlic,thyme,rosemary", "Edge-to-edge medium rare finished with brown-butter basting."),
    (4, "Cacio e Pepe", "20m", "Italian", "dish", 94.2, "pasta,parmesan,pecorino,black pepper,butter", "Starchy pasta water emulsified with toasted pepper and aged cheese."),
    (5, "Marcella Hazan Tomato Butter Sauce", "45m", "Italian", "dish", 93.8, "tomatoes,butter,onion,salt,pasta", "Three-ingredient velvet tomato sauce enriched with whole onion and butter."),
    (6, "Chicken Tikka Masala", "45m", "Indian", "dish", 93.4, "chicken,yogurt,tomatoes,garlic,ginger,cream,garam masala", "Charred spiced chicken simmered in smoky spiced tomato cream."),
    (7, "Beef Bourguignon", "150m", "French", "dish", 93.0, "beef,red wine,carrots,onion,mushrooms,garlic,bacon", "Red-wine braised beef chuck with mushrooms and pearl onions."),
    (8, "Pad Thai", "30m", "Asian", "dish", 92.6, "rice noodles,shrimp,eggs,tamarind,fish sauce,peanuts,lime", "Sweet-sour-savory wok rice noodles with crisp peanuts and lime."),
    (9, "Smash Burgers with Caramelized Onions", "20m", "American", "dish", 92.3, "ground beef,onion,cheddar,buns,butter", "Lacy crispy edges seared on cast iron."),
    (10, "Pan-Seared Salmon with Lemon Garlic Butter", "20m", "Mediterranean", "dish", 92.0, "salmon,butter,lemon,garlic,capers", "Crackling salmon skin with bright herb-caper pan sauce."),
    (11, "Chicken Piccata", "25m", "Italian", "dish", 91.6, "chicken breast,lemon,capers,white wine,butter", "Cutlets sautéed golden in bright lemon-caper white wine sauce."),
    (12, "Bolognese Ragu", "180m", "Italian", "dish", 91.4, "ground beef,pork,tomatoes,onion,carrots,celery,milk,wine", "Slow-simmered meat sauce enriched with whole milk and soffritto."),
    (13, "Miso-Glazed Black Cod / Salmon", "25m", "Asian", "dish", 91.0, "salmon,white miso,mirin,sake,soy sauce,sugar", "Broiled caramelized umami glaze in minutes."),
    (14, "Birria / Slow-Braised Beef Tacos", "120m", "Mexican", "dish", 90.8, "beef chuck,dried chiles,garlic,onion,corn tortillas,cilantro", "Rich chile-braised beef dipped crisp on the griddle."),
    (15, "Classic French Omelette", "10m", "French", "dish", 90.4, "eggs,butter,chives,salt", "Custardy pale curds folded around fresh herbs."),
    (16, "Mushroom Risotto", "40m", "Italian", "dish", 90.1, "arborio rice,mushrooms,shallots,white wine,chicken stock,parmesan,butter", "Creamy stirred rice infused with browned cremini and porcini."),
    (17, "Mapo Tofu", "25m", "Asian", "dish", 89.8, "tofu,ground pork,garlic,ginger,chili crisp,soy sauce,scallions", "Silky tofu in numbing, spicy fermented bean sauce."),
    (18, "Shakshuka", "25m", "Mediterranean", "dish", 89.5, "eggs,tomatoes,bell pepper,onion,garlic,cumin,feta", "Eggs poached directly in spiced tomato-pepper ragout."),
    (19, "Garlic Butter Shrimp Scampi", "20m", "Italian", "dish", 89.2, "shrimp,pasta,garlic,butter,white wine,lemon,parsley", "Briny shrimp tossed in garlic, lemon, and white wine."),
    (20, "Thai Green Curry", "30m", "Asian", "dish", 89.0, "chicken,coconut milk,green curry paste,bell pepper,basil,fish sauce,lime", "Fragrant coconut broth loaded with crisp vegetables."),
    (21, "Cajun Cast-Iron Blackened Chicken", "20m", "American", "dish", 88.7, "chicken thighs,paprika,garlic powder,thyme,butter", "Smoky spice-crusted thighs finished with lime or slaw."),
    (22, "Carnitas Crispy Pork Shoulder", "150m", "Mexican", "dish", 88.5, "pork shoulder,orange,lime,garlic,cumin,tortillas", "Tender citrus-braised pork broiled crisp at the end."),
    (23, "Steak Frites with Au Poivre Sauce", "35m", "French", "dish", 88.3, "steak,black pepper,shallots,brandy,heavy cream,butter", "Cracked-pepper crust with pan-deglazed cream sauce."),
    (24, "Eggplant Parmesan", "60m", "Italian", "dish", 88.0, "eggplant,tomatoes,mozzarella,parmesan,basil", "Layered crisp eggplant, marinara, and bubbly mozzarella."),
    (25, "Kung Pao Chicken", "25m", "Asian", "dish", 87.8, "chicken thighs,peanuts,dried chilies,soy sauce,vinegar,garlic,ginger", "Glossy sweet-spicy stir-fry with toasted peanuts."),
    (26, "Chana Masala", "30m", "Indian", "dish", 87.6, "chickpeas,tomatoes,onion,garlic,ginger,cumin,garam masala", "Hearty spiced chickpea stew bright with lemon and cilantro."),
    (27, "Gnocchi with Brown Butter & Sage", "15m", "Italian", "dish", 87.4, "gnocchi,butter,sage,parmesan,black pepper", "Pillow gnocchi crisped in nutty toasted sage butter."),
    (28, "Grilled Chicken Souvlaki & Tzatziki", "35m", "Mediterranean", "dish", 87.2, "chicken,lemon,oregano,garlic,yogurt,cucumber,pita", "Charred herb skewers paired with cool cucumber-dill yogurt."),
    (29, "Classic Chili Con Carne", "75m", "American", "dish", 87.0, "ground beef,beans,tomatoes,chili powder,cumin,onion,garlic", "Deep smoky beef and bean chili."),
    (30, "Pork Tonkatsu / Crispy Cutlets", "25m", "Asian", "dish", 86.8, "pork chops,panko,eggs,flour,cabbage", "Shattering panko crust with shredded cabbage and tangy sauce."),
    (31, "Lemon Herb Greek Roast Potatoes", "55m", "Mediterranean", "dish", 86.5, "potatoes,lemon,garlic,oregano,olive oil,chicken stock", "Custardy inside, lemon-crisp edges outside."),
    (32, "Moules Marinières (White Wine Mussels)", "20m", "French", "dish", 86.2, "mussels,white wine,shallots,garlic,butter,parsley", "Briny steaming pot made for crusty sourdough dipping."),
    (33, "Korean Bulgogi Beef Bowls", "25m", "Asian", "dish", 86.0, "beef,soy sauce,sesame oil,garlic,ginger,scallions,rice", "Savory-sweet seared beef ribbons over steamed rice."),
    (34, "Pesto alla Genovese Pasta", "20m", "Italian", "dish", 85.8, "pasta,basil,pine nuts,garlic,parmesan,olive oil", "Bright raw herb sauce loosened with pasta cooking water."),
    (35, "Crispy Skin Duck Breast", "25m", "French", "dish", 85.6, "duck breast,shallots,balsamic,honey,thyme", "Cold-pan rendered fat yielding ultra-crisp skin."),
    (36, "Braised Short Ribs", "180m", "American", "dish", 85.4, "beef short ribs,red wine,carrots,celery,onion,garlic,thyme", "Spoon-tender braised ribs with glossy reduction."),
    (37, "Chicken Enchiladas Rojas", "45m", "Mexican", "dish", 85.1, "chicken,corn tortillas,tomatoes,chili powder,cheese,onion", "Baked saucy rolled tortillas with melty jack cheese."),
    (38, "Palak Paneer", "35m", "Indian", "dish", 84.9, "spinach,paneer,onion,garlic,ginger,cumin,cream", "Velvety spiced spinach with golden browned cheese cubes."),
    (39, "Vodka Rigatoni (Spicy Alla Vodka)", "30m", "Italian", "dish", 84.7, "rigatoni,tomato paste,shallots,garlic,heavy cream,parmesan,chili flakes", "Rich caramelized tomato-paste cream clinging to rigatoni."),
    (40, "Crispy Fried Rice (Better Than Takeout)", "18m", "Asian", "dish", 84.5, "rice,eggs,soy sauce,sesame oil,scallions,peas,garlic", "High-heat wok-tossed day-old rice with crisp egg bits."),
    (41, "Sheet-Pan Fajitas (Steak or Chicken)", "25m", "Mexican", "dish", 84.2, "chicken,bell pepper,onion,lime,cumin,tortillas", "Blistered peppers and spiced protein on a scorching pan."),
    (42, "Pan-Roasted Pork Chops with Apple Cider", "25m", "American", "dish", 84.0, "pork chops,apple cider,butter,thyme,mustard,shallots", "Brined chops with sweet-tart cider mustard glaze."),
    (43, "Falafel & Tahini Platter", "35m", "Mediterranean", "dish", 83.8, "chickpeas,parsley,cilantro,garlic,cumin,tahini,lemon", "Herb-packed crisp fritters with creamy lemon tahini."),
    (44, "Mussels / Clams Linguine (Vongole)", "25m", "Italian", "dish", 83.6, "linguine,clams,garlic,white wine,chili flakes,parsley,olive oil", "Garlicky coastal Italian pasta in bright wine broth."),
    (45, "Butter Chicken (Murgh Makhani)", "45m", "Indian", "dish", 83.4, "chicken thighs,butter,tomatoes,cream,garlic,ginger,garam masala", "Velvety buttery spiced tomato gravy."),
    (46, "Crispy Baked Chicken Wings", "45m", "American", "dish", 83.2, "chicken wings,baking powder,garlic powder,butter,hot sauce", "Baking-powder dry brine for fryer-grade oven crunch."),
    (47, "Salade Niçoise / Seared Tuna Salad", "25m", "French", "dish", 83.0, "tuna,eggs,green beans,potatoes,olives,lemon,mustard", "Composed French bistro plate with Dijon vinaigrette."),
    (48, "Dan Dan Noodles", "20m", "Asian", "dish", 82.8, "noodles,ground pork,sesame paste,chili oil,soy sauce,garlic", "Savory-nutty Sichuan noodle bowl with crispy pork."),
    (49, "French Onion Soup", "65m", "French", "dish", 82.5, "onions,butter,beef stock,thyme,bread,gruyere", "Deeply caramelized sweet onions under broiled Gruyère toast."),
    (50, "Tiramisu", "30m", "Italian", "dish", 82.2, "mascarpone,eggs,sugar,espresso,ladyfingers,cocoa powder", "Light espresso-soaked dessert layered with whipped mascarpone."),
]

_WEEKNIGHT_25_HOF_ITEMS: List[Tuple[int, str, str, str, str, float, str, str]] = [
    (1, "20-Minute Garlic Butter Salmon & Broccolini", "20m", "Mediterranean", "dish", 95.0, "salmon,broccolini,butter,garlic,lemon", "Single-skillet flaky salmon with charred tender stems."),
    (2, "Spicy Rigatoni Alla Vodka", "25m", "Italian", "dish", 94.0, "rigatoni,tomato paste,shallots,heavy cream,parmesan", "Restaurant-grade pantry pasta in 25 minutes flat."),
    (3, "Sheet-Pan Honey Garlic Chicken & Veggies", "28m", "American", "dish", 93.2, "chicken thighs,honey,garlic,soy sauce,broccoli", "Sticky caramelized glaze with zero stovetop babysitting."),
    (4, "Ginger-Scallion Beef & Broccoli", "20m", "Asian", "dish", 92.6, "steak,broccoli,ginger,garlic,soy sauce,scallions", "Velveted flank steak in glossy savory wok sauce."),
    (5, "Garlic Shrimp Scampi Orzo", "20m", "Italian", "dish", 92.0, "shrimp,orzo,garlic,butter,lemon,white wine", "One-pot creamy orzo with snappy garlic shrimp."),
    (6, "15-Minute Smash Burgers", "15m", "American", "dish", 91.4, "ground beef,cheddar,onion,buns,butter", "Fastest high-reward dinner on a screaming hot skillet."),
    (7, "Weeknight Chickpea & Spinach Shakshuka", "20m", "Mediterranean", "dish", 90.8, "eggs,tomatoes,spinach,chickpeas,garlic,cumin", "Protein-packed pantry skillet ready with toasted bread."),
    (8, "Crispy Gnocchi with Sausage & Peas", "18m", "Italian", "dish", 90.2, "gnocchi,italian sausage,peas,parmesan,butter", "Pan-seared gnocchi (no boiling needed) tossed with sausage."),
    (9, "15-Minute Chili Crisp Peanut Noodles", "15m", "Asian", "dish", 89.6, "noodles,peanut butter,chili crisp,soy sauce,garlic,cucumber", "Silky umami noodles with zero prep fuss."),
    (10, "Chicken Paillard with Arugula Lemon Salad", "15m", "French", "dish", 89.0, "chicken breast,arugula,lemon,parmesan,olive oil", "Pounded thin cutlets seared in 4 minutes under dressed greens."),
    (11, "Black Bean & Sweet Potato Skillet Tacos", "25m", "Mexican", "dish", 88.5, "black beans,sweet potato,cumin,lime,tortillas,avocado", "Vibrant meatless taco night with crisp lime crema."),
    (12, "Miso Butter Ramen with Jammy Egg", "18m", "Asian", "dish", 88.0, "ramen noodles,miso,butter,eggs,garlic,scallions", "Upgraded instant-to-bistro broth in under 20 minutes."),
    (13, "Tuscan White Bean & Kale Sausage Skillet", "22m", "Italian", "dish", 87.5, "italian sausage,cannellini beans,kale,garlic,lemon", "Cozy 5-ingredient iron-skillet supper."),
    (14, "Seared Scallops with Lemon Herb Quinoa", "20m", "Mediterranean", "dish", 87.0, "scallops,butter,lemon,quinoa,parsley", "Golden crust seared in 3 minutes total."),
    (15, "Weeknight Teriyaki Chicken Bowls", "22m", "Asian", "dish", 86.5, "chicken thighs,soy sauce,mirin,honey,rice,broccoli", "Sticky glossy teriyaki without bottled sugar."),
    (16, "Lemon Pepper Cast-Iron Pork Chops", "18m", "American", "dish", 86.0, "pork chops,lemon,black pepper,butter,garlic", "Quick seared chops rested with lemon pan butter."),
    (17, "Tuna White Bean Mediterranean Melt", "12m", "Mediterranean", "dish", 85.5, "tuna,cannellini beans,lemon,capers,bread,parmesan", "Crispy open-faced pantry toastie."),
    (18, "20-Minute Curry Coconut Lentils", "20m", "Indian", "dish", 85.0, "red lentils,coconut milk,curry powder,garlic,ginger,spinach", "Creamy spiced dal using quick-cooking red lentils."),
    (19, "Steak Fajita Quesadillas", "20m", "Mexican", "dish", 84.5, "steak,bell pepper,onion,cheese,tortillas,lime", "Crisp griddled tortillas stuffed with charred steak."),
    (20, "Cacio e Pepe Tortellini with Peas", "12m", "Italian", "dish", 84.0, "tortellini,butter,black pepper,parmesan,peas", "Twelve-minute weeknight cheat code."),
    (21, "Sweet Chili Glazed Shrimp Tacos", "18m", "Mexican", "dish", 83.5, "shrimp,cabbage,lime,sweet chili sauce,tortillas", "Snappy shrimp tossed with crunchy lime slaw."),
    (22, "Pesto Caprese Chicken Skillet", "22m", "Italian", "dish", 83.0, "chicken breast,pesto,tomatoes,mozzarella,basil", "Melted mozzarella over seared pesto cutlets."),
    (23, "Speedy Egg Roll in a Bowl", "16m", "Asian", "dish", 82.5, "ground pork,cabbage,garlic,ginger,soy sauce,sesame oil", "One-wok crunch without wrapping."),
    (24, "Greek Chickpea & Feta Warm Grain Bowl", "18m", "Mediterranean", "dish", 82.0, "chickpeas,feta,cucumber,tomatoes,olive oil,lemon,oregano", "Bright zero-hassle balanced bowl."),
    (25, "Skillet Frittata with Herbs & Goat Cheese", "20m", "French", "dish", 81.5, "eggs,goat cheese,spinach,shallots,butter", "Clean-out-the-fridge dinner finished 4 minutes under the broiler."),
]

_TOP_50_PC_GAMES_ITEMS: List[Tuple[int, str, str, str, str, float, str, str]] = [
    (1, "Baldur's Gate 3", "2023", "RPG", "game", 97.0, "1086940", "Landmark reactive D&D RPG with boundless choice and tactical combat."),
    (2, "Half-Life 2", "2004", "Shooter", "game", 96.5, "220", "Genre-defining physics-driven sci-fi campaign through City 17."),
    (3, "Portal 2", "2011", "Puzzle", "game", 96.2, "620", "Razor-sharp portal puzzle design paired with unforgettable comedy."),
    (4, "The Witcher 3: Wild Hunt", "2015", "RPG", "game", 95.8, "292030", "Dark fantasy monster-hunting epic with peerless quest writing."),
    (5, "Elden Ring", "2022", "Action RPG", "game", 95.5, "1245620", "FromSoftware's vast open-world mastery of exploration and boss design."),
    (6, "Disco Elysium", "2019", "RPG", "game", 95.0, "632470", "Unmatched narrative detective RPG driven by 24 warring inner voices."),
    (7, "Red Dead Redemption 2", "2019", "Action Adventure", "game", 94.8, "1174180", "Sweeping 1899 American frontier drama with obsessive living-world detail."),
    (8, "Mass Effect Legendary Edition", "2021", "RPG", "game", 94.2, "1328670", "Complete Normandy space-opera trilogy carrying choices across three games."),
    (9, "Hades", "2020", "Roguelike", "game", 94.0, "1145360", "Kinetic Underworld roguelike where every failed run deepens story and builds."),
    (10, "Divinity: Original Sin 2", "2017", "RPG", "game", 93.8, "435150", "Deep elemental turn-based CRPG sandbox for solo or co-op campaigns."),
    (11, "Half-Life: Alyx", "2020", "Shooter", "game", 93.5, "546560", "Tactile VR showcase bridging City 17 between Half-Life 1 and 2."),
    (12, "Hollow Knight", "2017", "Metroidvania", "game", 93.3, "367520", "Atmospheric hand-drawn subterranean labyrinth of boss duels and secrets."),
    (13, "Outer Wilds", "2020", "Adventure", "game", 93.1, "753640", "Pure curiosity-driven 22-minute solar system mystery unlocked by knowledge."),
    (14, "Civilization V", "2010", "Strategy", "game", 92.8, "8930", "Timeless hex-grid 4X empire builder with 'one more turn' gravity."),
    (15, "Stardew Valley", "2016", "Simulation", "game", 92.6, "413150", "Beloved Pelican Town farming, mining, and seasonal community sim."),
    (16, "Subnautica", "2018", "Survival", "game", 92.4, "264710", "Descend into an eerie alien ocean gathering blueprints from sunlit reefs to abyss."),
    (17, "RimWorld", "2018", "Strategy", "game", 92.2, "294100", "Emergent sci-fi colony storyteller generating unforgettable tragedies and triumphs."),
    (18, "Factorio", "2020", "Automation", "game", 92.0, "427520", "Pure logistical crack — grow a crashed landing site into a megafactory."),
    (19, "Terraria", "2011", "Sandbox", "game", 91.8, "105600", "2D exploration, base building, and escalating boss progression sandbox."),
    (20, "Slay the Spire", "2019", "Roguelike", "game", 91.6, "646570", "The gold standard deckbuilding roguelike built on tight synergies."),
    (21, "God of War", "2022", "Action Adventure", "game", 91.4, "1593500", "Mythic Norse father-son journey anchored by visceral Leviathan Axe combat."),
    (22, "DOOM Eternal", "2020", "Shooter", "game", 91.2, "782330", "Relentless push-forward combat puzzle tuned at 144+ FPS."),
    (23, "Cyberpunk 2077", "2020", "Action RPG", "game", 91.0, "1091500", "Dense Night City sci-fi builds redeemed with Phantom Liberty and 2.0."),
    (24, "Sekiro: Shadows Die Twice", "2019", "Action", "game", 90.8, "814380", "Rhythmic sword-parry duels tuned to knife-edge precision."),
    (25, "XCOM 2", "2016", "Strategy", "game", 90.6, "268500", "Guerrilla tactical squads customized under agonizing permadeath tension."),
    (26, "The Elder Scrolls V: Skyrim", "2011", "RPG", "game", 90.4, "489830", "Forever moddable Nordic open world of guilds, dungeons, and dragons."),
    (27, "Fallout: New Vegas", "2010", "RPG", "game", 90.2, "22380", "Razor-sharp Mojave faction politics and roleplaying freedom."),
    (28, "BioShock", "2007", "Shooter", "game", 90.0, "7670", "Art-deco underwater dystopia Rapture blending plasmids and narrative twist."),
    (29, "Resident Evil 4", "2023", "Horror", "game", 89.8, "2050650", "Relentless pacing and tense parry combat reimagining a survival classic."),
    (30, "Left 4 Dead 2", "2009", "Co-op", "game", 89.6, "550", "Still the cleanest 4-player co-op zombie campaign Director ever built."),
    (31, "Total War: Warhammer III", "2022", "Strategy", "game", 89.4, "1142710", "Colossal fantasy Immortal Empires grand strategy meets real-time battles."),
    (32, "Valheim", "2021", "Survival", "game", 89.2, "892970", "Norse afterlife co-op survival climbing through bronze, iron, and biome bosses."),
    (33, "Age of Empires II: Definitive Edition", "2019", "Strategy", "game", 89.0, "813780", "Timeless RTS competitive and campaign benchmark."),
    (34, "Dark Souls III", "2016", "Action RPG", "game", 88.8, "374320", "Refined Lothric boss gauntlet capping the Dark Souls trilogy."),
    (35, "Persona 5 Royal", "2022", "RPG", "game", 88.6, "1687950", "Stylish Tokyo Phantom Thieves social-sim calendar meets dungeon crawling."),
    (36, "Crusader Kings III", "2020", "Strategy", "game", 88.4, "1158310", "Medieval dynastic soap opera disguised as a grand strategy map."),
    (37, "Vampire Survivors", "2022", "Roguelike", "game", 88.2, "1794680", "Bullet-heaven dopamines distilled to pure build evolution."),
    (38, "Satisfactory", "2024", "Automation", "game", 88.0, "526870", "First-person 3D alien planet factory architecture and train logistics."),
    (39, "Deep Rock Galactic", "2020", "Co-op", "game", 87.8, "548430", "Four dwarves carving procedural destructible caves for minerals and bugs."),
    (40, "Control Ultimate Edition", "2020", "Action Adventure", "game", 87.6, "870780", "Brutalist paranormal Federal Bureau shifting inside the Oldest House."),
    (41, "Celeste", "2018", "Platformer", "game", 87.4, "504230", "Precision mountain-climb platformer with instant respawns and heart."),
    (42, "Prey", "2017", "Immersive Sim", "game", 87.2, "480490", "Talos I space station sandbox where every problem has five solutions."),
    (43, "Dishonored", "2012", "Immersive Sim", "game", 87.0, "205100", "Dunwall blink-stealth clockwork assassination playground."),
    (44, "Return of the Obra Dinn", "2018", "Puzzle", "game", 86.8, "653530", "Monochrome 1807 insurance mystery solved strictly by deduction."),
    (45, "Kingdom Come: Deliverance", "2018", "RPG", "game", 86.6, "379430", "Grounded medieval Bohemia realism starting as an illiterate blacksmith's son."),
    (46, "Project Zomboid", "2013", "Survival", "game", 86.4, "108600", "Unforgiving isometric Knox Country survival simulation down to generators and stew."),
    (47, "Hades II", "2024", "Roguelike", "game", 86.2, "1145350", "Wield dark witchcraft across the Underworld and Olympus surface paths."),
    (48, "Bellwright", "2024", "Survival", "game", 86.0, "1812450", "Recruit villagers, automate settlements, and liberate Karvenia."),
    (49, "Palworld", "2024", "Survival", "game", 85.8, "1623730", "Monster-collecting open-world base crafting and automation."),
    (50, "Mount & Blade II: Bannerlord", "2022", "Strategy", "game", 85.6, "261550", "Command armies in first-person siege and Calradia feudal politics."),
]

BUILTIN_CURATED_LISTS: List[Dict[str, Any]] = [
    {
        "app_id": "watchroom",
        "slug": "vc-52-best-tv",
        "title": "Ranked: 52 Best TV Shows of All Time",
        "subtitle": "Visual Capitalist composite ranking blending IMDb, Rotten Tomatoes, and Metacritic (60% audience / 40% critic)",
        "source_name": "Visual Capitalist",
        "source_url": "https://www.visualcapitalist.com/best-tv-shows-of-all-time/",
        "score_label": "Score",
        "score_max": 100.0,
        "category_label": "Network",
        "items": _VC_52_BEST_TV_ITEMS,
    },
    {
        "app_id": "watchroom",
        "slug": "essential-films-25",
        "title": "25 Essential Films of All Time",
        "subtitle": "High-conviction cinema canon tracked against your Watchlist Queue & active subscriptions",
        "source_name": "Critics & Audience Canon",
        "source_url": "",
        "score_label": "Canon Score",
        "score_max": 100.0,
        "category_label": "Genre",
        "items": _ESSENTIAL_FILMS_25_ITEMS,
    },
    {
        "app_id": "chef",
        "slug": "essential-50-dishes",
        "title": "50 Essential Dishes to Master",
        "subtitle": "Landmark home-cook canon matched against your Recipe Vault, cook history, and pantry staples",
        "source_name": "Classic & Modern Canon",
        "source_url": "",
        "score_label": "Essential Score",
        "score_max": 100.0,
        "category_label": "Cuisine",
        "items": _ESSENTIAL_50_DISHES_ITEMS,
    },
    {
        "app_id": "chef",
        "slug": "weeknight-25-hof",
        "title": "25 Weeknight 30-Minute Hall of Fame",
        "subtitle": "Fast high-reward dinners under 30 minutes matched against your Pantry & Vault",
        "source_name": "Weeknight Canon",
        "source_url": "",
        "score_label": "Speed Score",
        "score_max": 100.0,
        "category_label": "Cuisine",
        "items": _WEEKNIGHT_25_HOF_ITEMS,
    },
    {
        "app_id": "sidequest",
        "slug": "top-50-pc-games",
        "title": "Top 50 Essential PC Games",
        "subtitle": "All-time PC classics & modern landmarks matched against your Steam library, playtime, wishlist, and Sidequest Atlases",
        "source_name": "PC Canon Composite",
        "source_url": "",
        "score_label": "Canon Score",
        "score_max": 100.0,
        "category_label": "Genre",
        "items": _TOP_50_PC_GAMES_ITEMS,
    },
]


def _norm_title(raw: str) -> str:
    txt = str(raw or "").lower()
    txt = re.sub(r"\([^)]*\)", " ", txt)
    txt = _NON_ALNUM_RE.sub(" ", txt)
    txt = _WS_RE.sub(" ", txt).strip()
    txt = _LEADING_ARTICLE_RE.sub("", txt).strip()
    return txt


def _title_tokens(raw: str) -> set[str]:
    norm = _norm_title(raw)
    return {tok for tok in norm.split() if len(tok) >= 3 and tok not in _STOPWORDS}


def init_curated_lists_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS core_curated_lists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id TEXT NOT NULL,
            slug TEXT NOT NULL,
            title TEXT NOT NULL,
            subtitle TEXT NOT NULL DEFAULT '',
            source_name TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            score_label TEXT NOT NULL DEFAULT 'Score',
            score_max REAL NOT NULL DEFAULT 100.0,
            category_label TEXT NOT NULL DEFAULT 'Category',
            is_builtin INTEGER NOT NULL DEFAULT 0,
            enabled_for_advice INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(app_id, slug)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS core_curated_list_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            list_id INTEGER NOT NULL,
            rank INTEGER NOT NULL,
            title TEXT NOT NULL,
            title_norm TEXT NOT NULL,
            year TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            sub_type TEXT NOT NULL DEFAULT '',
            score REAL,
            platform_hint TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            user_status TEXT NOT NULL DEFAULT '',
            user_rating INTEGER,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (list_id) REFERENCES core_curated_lists(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_curated_lists_app ON core_curated_lists(app_id, is_builtin DESC, id ASC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_curated_items_list ON core_curated_list_items(list_id, rank ASC)")

    now = datetime.now(timezone.utc).isoformat()
    for pack in BUILTIN_CURATED_LISTS:
        existing = conn.execute(
            "SELECT id FROM core_curated_lists WHERE app_id = ? AND slug = ?",
            (pack["app_id"], pack["slug"]),
        ).fetchone()
        if existing is not None:
            list_id = int(existing["id"])
            item_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM core_curated_list_items WHERE list_id = ?",
                    (list_id,),
                ).fetchone()[0]
            )
            if item_cnt > 0:
                continue
        else:
            cur = conn.execute(
                """
                INSERT INTO core_curated_lists (
                    app_id, slug, title, subtitle, source_name, source_url,
                    score_label, score_max, category_label, is_builtin, enabled_for_advice,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (
                    pack["app_id"],
                    pack["slug"],
                    pack["title"],
                    pack["subtitle"],
                    pack["source_name"],
                    pack["source_url"],
                    pack["score_label"],
                    float(pack["score_max"]),
                    pack["category_label"],
                    now,
                    now,
                ),
            )
            list_id = int(cur.lastrowid)

        for rank, title, year, category, sub_type, score, hint, note in pack["items"]:
            conn.execute(
                """
                INSERT INTO core_curated_list_items (
                    list_id, rank, title, title_norm, year, category, sub_type,
                    score, platform_hint, note, user_status, user_rating, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', NULL, ?)
                """,
                (
                    list_id,
                    int(rank),
                    title,
                    _norm_title(title),
                    year,
                    category,
                    sub_type,
                    float(score) if score is not None else None,
                    hint,
                    note,
                    now,
                ),
            )


def _validate_app_id(app_id: str) -> str:
    clean = str(app_id or "").strip().lower()
    if clean not in ALLOWED_CURATED_APPS:
        raise ValueError(f"Unsupported curated list app '{app_id}'. Expected one of: {sorted(ALLOWED_CURATED_APPS)}.")
    return clean


def _build_category_breakdown(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    counts: Dict[str, Dict[str, int]] = {}
    for it in items:
        cat = str(it.get("category") or "Other").strip() or "Other"
        bucket = counts.setdefault(cat, {"total": 0, "done": 0, "active": 0, "available": 0})
        bucket["total"] += 1
        st = it.get("match_state")
        if st == "done":
            bucket["done"] += 1
        elif st == "active":
            bucket["active"] += 1
        elif st == "available":
            bucket["available"] += 1
    out = [{"category": k, **v} for k, v in counts.items()]
    out.sort(key=lambda x: (-x["total"], x["category"]))
    return out


def _match_watchroom_items(
    conn: sqlite3.Connection,
    raw_items: List[sqlite3.Row],
) -> List[Dict[str, Any]]:
    from ..apps.watchroom.services import SERVICE_BY_ID

    queue_by_norm: Dict[str, Dict[str, Any]] = {}
    try:
        qrows = conn.execute(
            "SELECT id, source, media_type, external_id, title, status, services_json, user_rating FROM watchroom_queue"
        ).fetchall()
        for qr in qrows:
            norm = _norm_title(str(qr["title"] or ""))
            if not norm:
                continue
            try:
                q_svcs = json.loads(str(qr["services_json"] or "[]"))
            except Exception:
                q_svcs = []
            queue_by_norm[norm] = {
                "id": int(qr["id"]),
                "source": str(qr["source"] or "tmdb"),
                "media_type": str(qr["media_type"] or "tv"),
                "external_id": str(qr["external_id"] or ""),
                "status": str(qr["status"] or "want").lower(),
                "services": q_svcs if isinstance(q_svcs, list) else [],
                "user_rating": qr["user_rating"],
            }
    except sqlite3.OperationalError:
        pass

    enabled_subs: set[str] = set()
    try:
        srows = conn.execute(
            "SELECT service_id FROM watchroom_subscriptions WHERE enabled = 1"
        ).fetchall()
        enabled_subs = {str(r["service_id"]).strip().lower() for r in srows}
    except sqlite3.OperationalError:
        pass

    enriched: List[Dict[str, Any]] = []
    for r in raw_items:
        norm = str(r["title_norm"] or _norm_title(str(r["title"])))
        qm = queue_by_norm.get(norm)
        user_status = str(r["user_status"] or "").strip().lower()
        hint = str(r["platform_hint"] or "").strip().lower()

        svc_label = SERVICE_BY_ID[hint]["short_name"] if hint in SERVICE_BY_ID else hint.upper()
        on_enabled_sub = bool(hint and hint in enabled_subs)
        if qm and not on_enabled_sub:
            on_enabled_sub = any(str(s).lower() in enabled_subs for s in (qm.get("services") or []))

        match_state = "unmatched"
        match_label = ""
        if user_status == "skip":
            match_state = "skipped"
            match_label = "Skipped"
        elif user_status == "done" or (qm and qm["status"] == "completed"):
            match_state = "done"
            match_label = "Watched"
        elif user_status == "queued" or (qm and qm["status"] in ("watching", "want")):
            match_state = "active"
            match_label = "Watching" if (qm and qm["status"] == "watching") else "In Queue"
        elif on_enabled_sub:
            match_state = "available"
            match_label = f"On {svc_label or 'Sub'}"

        enriched.append(
            {
                "id": int(r["id"]),
                "list_id": int(r["list_id"]),
                "rank": int(r["rank"]),
                "title": str(r["title"]),
                "year": str(r["year"] or ""),
                "category": str(r["category"] or ""),
                "sub_type": str(r["sub_type"] or "tv"),
                "score": float(r["score"]) if r["score"] is not None else None,
                "platform_hint": hint,
                "note": str(r["note"] or ""),
                "user_status": user_status,
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "match_state": match_state,
                "match_label": match_label,
                "matched_local_id": qm["id"] if qm else None,
                "matched_meta": {
                    "queue_status": qm["status"] if qm else None,
                    "source": qm["source"] if qm else None,
                    "external_id": qm["external_id"] if qm else None,
                    "service_short": svc_label,
                    "on_sub": on_enabled_sub,
                },
            }
        )
    return enriched


def _match_chef_items(
    raw_items: List[sqlite3.Row],
) -> List[Dict[str, Any]]:
    from ..apps.chef import db as chef_db

    recipes: List[Dict[str, Any]] = []
    pantry_tokens: set[str] = set()
    pantry_names: List[str] = []
    try:
        chef_conn = chef_db.get_chef_connection()
        try:
            rrows = chef_conn.execute(
                "SELECT id, title, cuisine, cook_count, rating, favorite, ingredients_json FROM chef_recipes"
            ).fetchall()
            for rr in rrows:
                rec_title = str(rr["title"] or "")
                recipes.append(
                    {
                        "id": int(rr["id"]),
                        "title": rec_title,
                        "norm": _norm_title(rec_title),
                        "tokens": _title_tokens(rec_title),
                        "cook_count": int(rr["cook_count"] or 0),
                        "rating": rr["rating"],
                        "favorite": bool(rr["favorite"]),
                        "ingredients_json": str(rr["ingredients_json"] or "[]"),
                    }
                )
            prows = chef_conn.execute(
                "SELECT item_name FROM chef_pantry_items"
            ).fetchall()
            for pr in prows:
                pname = str(pr["item_name"] or "").strip().lower()
                if pname:
                    pantry_names.append(pname)
                    for tok in _title_tokens(pname):
                        pantry_tokens.add(tok)
        finally:
            chef_conn.close()
    except Exception:
        pass

    recipe_by_norm = {rec["norm"]: rec for rec in recipes if rec["norm"]}

    def _find_best_recipe(item_title: str) -> Optional[Dict[str, Any]]:
        norm = _norm_title(item_title)
        if not norm:
            return None
        if norm in recipe_by_norm:
            return recipe_by_norm[norm]
        itoks = _title_tokens(item_title)
        best: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for rec in recipes:
            rnorm = rec["norm"]
            if len(norm) >= 5 and (norm in rnorm or rnorm in norm):
                score = 0.9
            elif itoks and rec["tokens"]:
                overlap = len(itoks & rec["tokens"])
                if overlap == 0:
                    continue
                union = len(itoks | rec["tokens"])
                score = overlap / max(1, union)
                if overlap >= 2 and score >= 0.5:
                    score = max(score, 0.7)
            else:
                continue
            if score >= 0.65 and score > best_score:
                best = rec
                best_score = score
        return best

    def _calc_pantry_pct(hint_csv: str, rec: Optional[Dict[str, Any]]) -> int:
        if not pantry_names:
            return 0
        req_items: List[str] = []
        if hint_csv.strip():
            req_items = [x.strip().lower() for x in hint_csv.split(",") if x.strip()]
        elif rec is not None:
            try:
                parsed = json.loads(rec.get("ingredients_json") or "[]")
                for ing in parsed[:10]:
                    if isinstance(ing, dict):
                        nm = str(ing.get("item") or ing.get("name") or "").strip().lower()
                    else:
                        nm = str(ing).strip().lower()
                    if nm:
                        req_items.append(nm)
            except Exception:
                pass
        if not req_items:
            return 0
        hits = 0
        for req in req_items:
            rtoks = _title_tokens(req)
            if any(req in pn or pn in req for pn in pantry_names) or (rtoks and rtoks & pantry_tokens):
                hits += 1
        return int(round((hits / len(req_items)) * 100))

    enriched: List[Dict[str, Any]] = []
    for r in raw_items:
        title = str(r["title"])
        hint = str(r["platform_hint"] or "")
        user_status = str(r["user_status"] or "").strip().lower()
        rec = _find_best_recipe(title)
        pantry_pct = _calc_pantry_pct(hint, rec)

        match_state = "unmatched"
        match_label = ""
        if user_status == "skip":
            match_state = "skipped"
            match_label = "Skipped"
        elif user_status == "done" or (rec is not None and rec["cook_count"] > 0):
            match_state = "done"
            match_label = "Cooked"
        elif user_status == "queued" or rec is not None:
            match_state = "active"
            match_label = "In Vault"
        elif pantry_pct >= 50:
            match_state = "available"
            match_label = f"Pantry {pantry_pct}%"

        enriched.append(
            {
                "id": int(r["id"]),
                "list_id": int(r["list_id"]),
                "rank": int(r["rank"]),
                "title": title,
                "year": str(r["year"] or ""),
                "category": str(r["category"] or ""),
                "sub_type": str(r["sub_type"] or "dish"),
                "score": float(r["score"]) if r["score"] is not None else None,
                "platform_hint": hint,
                "note": str(r["note"] or ""),
                "user_status": user_status,
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "match_state": match_state,
                "match_label": match_label,
                "matched_local_id": rec["id"] if rec else None,
                "matched_meta": {
                    "recipe_id": rec["id"] if rec else None,
                    "recipe_title": rec["title"] if rec else None,
                    "cook_count": rec["cook_count"] if rec else 0,
                    "pantry_match_pct": pantry_pct,
                },
            }
        )
    return enriched


def _match_generic_items(raw_items: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    enriched: List[Dict[str, Any]] = []
    for r in raw_items:
        user_status = str(r["user_status"] or "").strip().lower()
        match_state = "unmatched"
        match_label = ""
        if user_status == "done":
            match_state = "done"
            match_label = "Completed"
        elif user_status == "queued":
            match_state = "active"
            match_label = "Queued"
        elif user_status == "skip":
            match_state = "skipped"
            match_label = "Skipped"
        enriched.append(
            {
                "id": int(r["id"]),
                "list_id": int(r["list_id"]),
                "rank": int(r["rank"]),
                "title": str(r["title"]),
                "year": str(r["year"] or ""),
                "category": str(r["category"] or ""),
                "sub_type": str(r["sub_type"] or ""),
                "score": float(r["score"]) if r["score"] is not None else None,
                "platform_hint": str(r["platform_hint"] or ""),
                "note": str(r["note"] or ""),
                "user_status": user_status,
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "match_state": match_state,
                "match_label": match_label,
                "matched_local_id": None,
                "matched_meta": {},
            }
        )
    return enriched


def _match_sidequest_items(raw_items: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    from ..apps.sidequest import db as sq_db

    lib_by_appid: Dict[int, Dict[str, Any]] = {}
    lib_by_norm: Dict[str, Dict[str, Any]] = {}
    wish_by_appid: Dict[int, Dict[str, Any]] = {}
    wish_by_norm: Dict[str, Dict[str, Any]] = {}
    atlas_by_norm: Dict[str, str] = {}

    try:
        sq_conn = sq_db.get_sidequest_connection()
        try:
            for r in sq_conn.execute(
                "SELECT id, steam_appid, title, title_norm, status, installed, playtime_forever_min, companion_game_id, header_image_url "
                "FROM sq_library_games WHERE hidden = 0"
            ).fetchall():
                item_dict = {
                    "id": int(r["id"]),
                    "steam_appid": int(r["steam_appid"]) if r["steam_appid"] is not None else None,
                    "status": str(r["status"] or "backlog").lower(),
                    "installed": bool(r["installed"]),
                    "playtime_min": int(r["playtime_forever_min"] or 0),
                    "companion_game_id": str(r["companion_game_id"] or ""),
                    "header_image_url": str(r["header_image_url"] or ""),
                }
                if item_dict["steam_appid"] is not None:
                    lib_by_appid[item_dict["steam_appid"]] = item_dict
                tn = str(r["title_norm"] or _norm_title(str(r["title"])))
                if tn:
                    lib_by_norm[tn] = item_dict

            for w in sq_conn.execute(
                "SELECT steam_appid, title, title_norm, discount_pct, header_image_url FROM sq_wishlist_items"
            ).fetchall():
                wd = {
                    "steam_appid": int(w["steam_appid"]),
                    "discount_pct": int(w["discount_pct"] or 0),
                    "header_image_url": str(w["header_image_url"] or ""),
                }
                if wd["steam_appid"] > 0:
                    wish_by_appid[wd["steam_appid"]] = wd
                tn = str(w["title_norm"] or _norm_title(str(w["title"])))
                if tn:
                    wish_by_norm[tn] = wd

            for g in sq_conn.execute("SELECT id, name FROM sq_games").fetchall():
                gn = _norm_title(str(g["name"]))
                if gn:
                    atlas_by_norm[gn] = str(g["id"])
        finally:
            sq_conn.close()
    except Exception:
        pass

    enriched: List[Dict[str, Any]] = []
    for r in raw_items:
        title = str(r["title"])
        tn = str(r["title_norm"] or _norm_title(title))
        hint = str(r["platform_hint"] or "").strip()
        hint_appid: Optional[int] = int(hint) if hint.isdigit() else None
        user_status = str(r["user_status"] or "").strip().lower()

        lib = (lib_by_appid.get(hint_appid) if hint_appid else None) or lib_by_norm.get(tn)
        wish = (wish_by_appid.get(hint_appid) if hint_appid else None) or wish_by_norm.get(tn)
        atlas_id = (lib["companion_game_id"] if lib and lib.get("companion_game_id") else "") or atlas_by_norm.get(tn, "")
        resolved_appid = lib["steam_appid"] if lib else (wish["steam_appid"] if wish else hint_appid)
        image_url = (
            (lib.get("header_image_url") if lib else "")
            or (wish.get("header_image_url") if wish else "")
            or (
                f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{int(resolved_appid)}/header.jpg"
                if resolved_appid and int(resolved_appid) > 0
                else ""
            )
        )

        match_state = "unmatched"
        match_label = ""
        if user_status == "skip":
            match_state = "skipped"
            match_label = "Skipped"
        elif user_status == "done" or (lib and lib["status"] == "completed"):
            match_state = "done"
            match_label = "Completed"
        elif user_status == "queued" or (lib and lib["status"] in ("playing", "next_up")):
            match_state = "active"
            match_label = "Playing" if (lib and lib["status"] == "playing") else "Next Up"
        elif atlas_id and not lib:
            match_state = "active"
            match_label = "Atlas Active"
        elif lib:
            match_state = "available"
            hrs = round(lib["playtime_min"] / 60.0, 1)
            if lib["installed"]:
                match_label = f"Installed · {hrs}h" if hrs > 0 else "Installed"
            else:
                match_label = f"Owned · {hrs}h" if hrs > 0 else "Owned (Steam)"
        elif wish:
            match_state = "available"
            disc = int(wish["discount_pct"] or 0)
            match_label = f"Wishlist (-{disc}%)" if disc > 0 else "Wishlisted"

        enriched.append(
            {
                "id": int(r["id"]),
                "list_id": int(r["list_id"]),
                "rank": int(r["rank"]),
                "title": title,
                "year": str(r["year"] or ""),
                "category": str(r["category"] or ""),
                "sub_type": str(r["sub_type"] or "game"),
                "score": float(r["score"]) if r["score"] is not None else None,
                "platform_hint": hint,
                "note": str(r["note"] or ""),
                "user_status": user_status,
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "match_state": match_state,
                "match_label": match_label,
                "matched_local_id": lib["id"] if lib else None,
                "matched_meta": {
                    "library_id": lib["id"] if lib else None,
                    "steam_appid": resolved_appid,
                    "companion_game_id": atlas_id or None,
                    "installed": lib["installed"] if lib else False,
                    "wishlisted": bool(wish),
                    "image_url": image_url,
                },
            }
        )
    return enriched


def _hydrate_list_row(conn: sqlite3.Connection, list_row: sqlite3.Row) -> Dict[str, Any]:
    list_id = int(list_row["id"])
    app_id = str(list_row["app_id"])
    raw_items = conn.execute(
        "SELECT * FROM core_curated_list_items WHERE list_id = ? ORDER BY rank ASC, id ASC",
        (list_id,),
    ).fetchall()

    if app_id == "watchroom":
        items = _match_watchroom_items(conn, raw_items)
    elif app_id == "chef":
        items = _match_chef_items(raw_items)
    elif app_id == "sidequest":
        items = _match_sidequest_items(raw_items)
    else:
        items = _match_generic_items(raw_items)

    total = len(items)
    done_cnt = sum(1 for it in items if it["match_state"] == "done")
    active_cnt = sum(1 for it in items if it["match_state"] == "active")
    avail_cnt = sum(1 for it in items if it["match_state"] == "available")
    completion_pct = round((done_cnt / total) * 100.0, 1) if total > 0 else 0.0

    return {
        "id": list_id,
        "app_id": app_id,
        "slug": str(list_row["slug"]),
        "title": str(list_row["title"]),
        "subtitle": str(list_row["subtitle"] or ""),
        "source_name": str(list_row["source_name"] or ""),
        "source_url": str(list_row["source_url"] or ""),
        "score_label": str(list_row["score_label"] or "Score"),
        "score_max": float(list_row["score_max"] or 100.0),
        "category_label": str(list_row["category_label"] or "Category"),
        "is_builtin": bool(list_row["is_builtin"]),
        "enabled_for_advice": bool(list_row["enabled_for_advice"]),
        "total_items": total,
        "done_count": done_cnt,
        "active_count": active_cnt,
        "available_count": avail_cnt,
        "completion_pct": completion_pct,
        "category_breakdown": _build_category_breakdown(items),
        "items": items,
        "created_at": str(list_row["created_at"]),
        "updated_at": str(list_row["updated_at"]),
    }


def list_curated_lists(conn: sqlite3.Connection, app_id: str) -> List[Dict[str, Any]]:
    clean_app = _validate_app_id(app_id)
    init_curated_lists_schema(conn)
    rows = conn.execute(
        "SELECT * FROM core_curated_lists WHERE app_id = ? ORDER BY is_builtin DESC, id ASC",
        (clean_app,),
    ).fetchall()
    return [_hydrate_list_row(conn, r) for r in rows]


def update_curated_item(
    conn: sqlite3.Connection,
    app_id: str,
    item_id: int,
    *,
    user_status: Optional[str] = None,
    user_rating: Optional[int] = None,
) -> Dict[str, Any]:
    clean_app = _validate_app_id(app_id)
    row = conn.execute(
        """
        SELECT i.id, i.list_id, l.app_id
        FROM core_curated_list_items i
        JOIN core_curated_lists l ON l.id = i.list_id
        WHERE i.id = ? AND l.app_id = ?
        """,
        (int(item_id), clean_app),
    ).fetchone()
    if row is None:
        raise LookupError("Curated list item not found.")

    now = datetime.now(timezone.utc).isoformat()
    updates: List[str] = ["updated_at = ?"]
    params: List[Any] = [now]
    if user_status is not None:
        st = str(user_status).strip().lower()
        if st not in VALID_USER_STATUSES:
            raise ValueError(f"Invalid user_status '{st}'.")
        updates.append("user_status = ?")
        params.append(st)
    if user_rating is not None:
        r_val = max(1, min(5, int(user_rating))) if int(user_rating) > 0 else None
        updates.append("user_rating = ?")
        params.append(r_val)

    params.append(int(item_id))
    conn.execute(
        f"UPDATE core_curated_list_items SET {', '.join(updates)} WHERE id = ?",
        params,
    )
    conn.execute("UPDATE core_curated_lists SET updated_at = ? WHERE id = ?", (now, int(row["list_id"])))
    conn.commit()
    list_row = conn.execute("SELECT * FROM core_curated_lists WHERE id = ?", (int(row["list_id"]),)).fetchone()
    return _hydrate_list_row(conn, list_row)


def update_curated_list(
    conn: sqlite3.Connection,
    app_id: str,
    list_id: int,
    *,
    enabled_for_advice: Optional[bool] = None,
    title: Optional[str] = None,
) -> Dict[str, Any]:
    clean_app = _validate_app_id(app_id)
    list_row = conn.execute(
        "SELECT * FROM core_curated_lists WHERE id = ? AND app_id = ?",
        (int(list_id), clean_app),
    ).fetchone()
    if list_row is None:
        raise LookupError("Curated list not found.")

    now = datetime.now(timezone.utc).isoformat()
    updates = ["updated_at = ?"]
    params: List[Any] = [now]
    if enabled_for_advice is not None:
        updates.append("enabled_for_advice = ?")
        params.append(1 if enabled_for_advice else 0)
    if title is not None and title.strip():
        updates.append("title = ?")
        params.append(title.strip()[:140])
    params.append(int(list_id))
    conn.execute(f"UPDATE core_curated_lists SET {', '.join(updates)} WHERE id = ?", params)
    conn.commit()
    refreshed = conn.execute("SELECT * FROM core_curated_lists WHERE id = ?", (int(list_id),)).fetchone()
    return _hydrate_list_row(conn, refreshed)


def delete_curated_list(conn: sqlite3.Connection, app_id: str, list_id: int) -> None:
    clean_app = _validate_app_id(app_id)
    row = conn.execute(
        "SELECT id, is_builtin FROM core_curated_lists WHERE id = ? AND app_id = ?",
        (int(list_id), clean_app),
    ).fetchone()
    if row is None:
        raise LookupError("Curated list not found.")
    if int(row["is_builtin"] or 0) == 1:
        raise ValueError("Built-in starter lists cannot be deleted (toggle 'Use in AI Advice' off instead).")
    conn.execute("DELETE FROM core_curated_lists WHERE id = ?", (int(list_id),))
    conn.commit()


def _call_curated_llm_json(conn: sqlite3.Connection, app_id: str, prompt: str) -> Dict[str, Any]:
    core_cfg = get_core_settings(conn)
    local_enabled = bool(core_cfg.get("local_llm_enabled", False))
    local_mode = str(core_cfg.get("local_llm_mode") or "hybrid").strip().lower()
    api_key = ""
    try:
        api_key = require_gemini_key(conn, app_id=app_id)
    except ValueError:
        api_key = ""

    if local_enabled and (local_mode == "local_only" or not api_key):
        parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.1, timeout=75)
        return parsed
    if api_key:
        return call_gemini_json(
            api_key,
            prompt,
            temperature=0.1,
            timeout=60,
            model=DEFAULT_GEMINI_MODEL,
            thinking_level="minimal",
        )
    if local_enabled:
        parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.1, timeout=75)
        return parsed
    raise ValueError("Configure either a Gemini API key or Local LLM in System Settings to import curated lists.")


def _call_curated_vision_json(
    conn: sqlite3.Connection,
    app_id: str,
    prompt: str,
    mime_type: str,
    image_bytes: bytes,
) -> Dict[str, Any]:
    core_cfg = get_core_settings(conn)
    local_enabled = bool(core_cfg.get("local_llm_enabled", False))
    local_mode = str(core_cfg.get("local_llm_mode") or "hybrid").strip().lower()
    api_key = ""
    try:
        api_key = require_gemini_key(conn, app_id=app_id)
    except ValueError:
        api_key = ""

    if api_key and local_mode != "local_only":
        return call_gemini_multimodal_json(
            api_key,
            prompt,
            mime_type=mime_type,
            file_bytes=image_bytes,
            temperature=0.1,
            timeout=75,
        )
    if local_enabled:
        with Image.open(io.BytesIO(image_bytes)) as im:
            rgb = im.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=92)
            jpeg_bytes = buf.getvalue()
        parsed, _ = call_local_vision_json(conn, prompt, [jpeg_bytes], temperature=0.1, timeout=90)
        return parsed
    raise ValueError("Configure a Gemini API key or a Local Vision model to extract lists from screenshots.")


def _fetch_url_readable_text(url: str) -> Tuple[str, str]:
    safe_url = validate_outbound_url(url)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Credenza/1.7"}
    resp = requests.get(safe_url, headers=headers, timeout=(5.0, 12.0))
    resp.encoding = "utf-8"
    if resp.status_code >= 400 or not resp.text:
        raise ValueError(f"Could not fetch URL (HTTP {resp.status_code}). Try pasting the list text or screenshot instead.")
    soup = BeautifulSoup(resp.text, "html.parser")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "svg", "footer", "nav"]):
        tag.decompose()
    lines = [ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip()]
    return page_title, "\n".join(lines)[:28_000]


def _save_extracted_curated_list(
    conn: sqlite3.Connection,
    app_id: str,
    extracted: Dict[str, Any],
    *,
    title_override: str = "",
    source_name_override: str = "",
    source_url: str = "",
    category_label_override: str = "",
    score_label_override: str = "",
) -> Dict[str, Any]:
    raw_items = extracted.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("No ranked items could be extracted from the provided source.")

    clean_title = (title_override or str(extracted.get("title") or "")).strip()[:140] or "Imported Curated List"
    clean_sub = str(extracted.get("subtitle") or "").strip()[:240]
    clean_source = (source_name_override or str(extracted.get("source_name") or "")).strip()[:80] or "Custom Import"
    default_cat_label = "Network" if app_id == "watchroom" else ("Cuisine" if app_id == "chef" else "Genre")
    clean_cat_label = (category_label_override or str(extracted.get("category_label") or "")).strip()[:40] or default_cat_label
    clean_score_label = (score_label_override or str(extracted.get("score_label") or "")).strip()[:40] or "Score"
    try:
        score_max = float(extracted.get("score_max") or 100.0)
        if score_max <= 0:
            score_max = 100.0
    except (TypeError, ValueError):
        score_max = 100.0

    slug = f"custom-{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO core_curated_lists (
            app_id, slug, title, subtitle, source_name, source_url,
            score_label, score_max, category_label, is_builtin, enabled_for_advice,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
        """,
        (
            app_id,
            slug,
            clean_title,
            clean_sub,
            clean_source,
            source_url.strip()[:500],
            clean_score_label,
            score_max,
            clean_cat_label,
            now,
            now,
        ),
    )
    list_id = int(cur.lastrowid)

    seen_norms: set[str] = set()
    inserted = 0
    for idx, raw in enumerate(raw_items[:120], start=1):
        if not isinstance(raw, dict):
            continue
        it_title = str(raw.get("title") or raw.get("name") or "").strip()
        if not it_title:
            continue
        norm = _norm_title(it_title)
        if norm in seen_norms:
            continue
        seen_norms.add(norm)
        try:
            rank = int(raw.get("rank") or (inserted + 1))
        except (TypeError, ValueError):
            rank = inserted + 1
        raw_score = raw.get("score")
        try:
            score_val = round(float(raw_score), 2) if raw_score is not None and raw_score != "" else None
        except (TypeError, ValueError):
            score_val = None
        if score_val is None:
            score_val = round(max(10.0, score_max - inserted * (score_max * 0.45 / max(10, len(raw_items)))), 1)
        conn.execute(
            """
            INSERT INTO core_curated_list_items (
                list_id, rank, title, title_norm, year, category, sub_type,
                score, platform_hint, note, user_status, user_rating, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', NULL, ?)
            """,
            (
                list_id,
                rank,
                it_title[:160],
                norm,
                str(raw.get("year") or raw.get("time") or "")[:24],
                str(raw.get("category") or "")[:48],
                str(raw.get("sub_type") or ("tv" if app_id == "watchroom" else ("dish" if app_id == "chef" else "game")))[:24],
                score_val,
                str(raw.get("platform_hint") or "")[:180],
                str(raw.get("note") or "")[:240],
                now,
            ),
        )
        inserted += 1

    if inserted == 0:
        conn.execute("DELETE FROM core_curated_lists WHERE id = ?", (list_id,))
        conn.commit()
        raise ValueError("Extracted items were empty after normalization.")

    conn.commit()
    list_row = conn.execute("SELECT * FROM core_curated_lists WHERE id = ?", (list_id,)).fetchone()
    return _hydrate_list_row(conn, list_row)


def _extraction_schema_prompt(app_id: str) -> str:
    domain_hint = (
        'TV shows or movies (use sub_type "tv" or "movie", category = Network/Streaming or Genre, platform_hint = lowercase service id like "netflix", "max", "hulu", "prime", "appletv", "disney", "paramount", "peacock" if known)'
        if app_id == "watchroom"
        else 'culinary dishes or recipes (use sub_type "dish", category = Cuisine like "Italian", "French", "Asian", "Mexican", "American", year = short prep/cook time like "30m", platform_hint = comma-separated 3-6 key ingredients)'
        if app_id == "chef"
        else 'video games (use sub_type "game", category = Genre, platform_hint = platform/store)'
    )
    return (
        f"Extract the ranked/curated list of {domain_hint} into strict JSON.\n"
        "Return a single JSON object with keys:\n"
        '- "title": string (list title)\n'
        '- "subtitle": string (short methodology/scope summary)\n'
        '- "source_name": string (publication/creator)\n'
        '- "category_label": string (e.g. "Network" or "Cuisine")\n'
        '- "score_label": string (e.g. "Score" or "Rating")\n'
        '- "score_max": number (typically 100 or 10)\n'
        '- "items": array of objects (up to 100, preserving original rank order): '
        '{"rank": int, "title": string, "year": string, "category": string, "sub_type": string, "score": number|null, "platform_hint": string, "note": string}\n'
    )


def import_curated_list_from_text_or_url(
    conn: sqlite3.Connection,
    app_id: str,
    *,
    title: str = "",
    source_name: str = "",
    source_url: str = "",
    raw_text: str = "",
    category_label: str = "",
    score_label: str = "",
) -> Dict[str, Any]:
    clean_app = _validate_app_id(app_id)
    init_curated_lists_schema(conn)

    body_text = (raw_text or "").strip()
    page_title = ""
    if source_url.strip() and not body_text:
        page_title, body_text = _fetch_url_readable_text(source_url.strip())

    if not body_text:
        raise ValueError("Provide a list URL or paste list text to import.")

    prompt = (
        _extraction_schema_prompt(clean_app)
        + (f"\nUser title hint: {title.strip() or page_title}\n" if (title.strip() or page_title) else "\n")
        + f"Source content:\n{body_text[:28_000]}"
    )
    extracted = _call_curated_llm_json(conn, clean_app, prompt)
    return _save_extracted_curated_list(
        conn,
        clean_app,
        extracted,
        title_override=title or page_title,
        source_name_override=source_name,
        source_url=source_url,
        category_label_override=category_label,
        score_label_override=score_label,
    )


def import_curated_list_from_image(
    conn: sqlite3.Connection,
    app_id: str,
    *,
    image_bytes: bytes,
    mime_type: str = "image/png",
    title: str = "",
    source_name: str = "",
    source_url: str = "",
) -> Dict[str, Any]:
    clean_app = _validate_app_id(app_id)
    init_curated_lists_schema(conn)
    if not image_bytes:
        raise ValueError("Uploaded image file is empty.")

    prompt = (
        "Read every visible ranked entry from this infographic / chart / list screenshot.\n"
        + _extraction_schema_prompt(clean_app)
        + (f"\nTitle hint: {title.strip()}\n" if title.strip() else "")
    )
    extracted = _call_curated_vision_json(conn, clean_app, prompt, mime_type=mime_type, image_bytes=image_bytes)
    return _save_extracted_curated_list(
        conn,
        clean_app,
        extracted,
        title_override=title,
        source_name_override=source_name,
        source_url=source_url,
    )


def build_curated_advice_context(
    conn: sqlite3.Connection,
    app_id: str,
    *,
    max_done: int = 6,
    max_next: int = 10,
) -> str:
    """Build a compact prompt block summarizing completed favorites + top uncompleted canonical picks."""
    lists = [lst for lst in list_curated_lists(conn, app_id) if lst.get("enabled_for_advice")]
    if not lists:
        return ""

    done_examples: List[str] = []
    ready_next: List[str] = []
    other_next: List[str] = []

    for lst in lists:
        lname = lst["title"]
        for it in lst["items"]:
            st = it["match_state"]
            if st == "skipped":
                continue
            score_txt = f"{it['score']}" if it.get("score") is not None else "ranked"
            cat_txt = f", {it['category']}" if it.get("category") else ""
            if st == "done":
                if len(done_examples) < max_done:
                    done_examples.append(f"{it['title']} (#{it['rank']} in {lname}, {score_txt}{cat_txt})")
            elif st in ("available", "active"):
                if len(ready_next) < max_next:
                    tag = it.get("match_label") or st
                    ready_next.append(f"#{it['rank']} {it['title']} ({score_txt}{cat_txt}; {tag}; list: {lname})")
            elif len(other_next) < max_next:
                other_next.append(f"#{it['rank']} {it['title']} ({score_txt}{cat_txt}; list: {lname})")

    if not done_examples and not ready_next and not other_next:
        return ""

    lines: List[str] = ["Curated Canon Lists Signal (prioritize acclaimed gaps & taste calibration):"]
    if done_examples:
        lines.append("- Already Completed/Mastered from Lists: " + "; ".join(done_examples[:max_done]))
    candidates = ready_next[:max_next] if ready_next else other_next[:max_next]
    if candidates:
        label = "Playable / Matched Canon Candidates" if ready_next else "Top Uncompleted Canon Candidates"
        lines.append(f"- {label}: " + "; ".join(candidates))
    return "\n".join(lines)
