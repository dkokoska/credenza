from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

EDITORIAL_DOMAINS: set[str] = {
    "seriouseats.com",
    "bbcgoodfood.com",
    "epicurious.com",
    "food52.com",
    "nytimes.com",
    "cooking.nytimes.com",
    "bonappetit.com",
    "americastestkitchen.com",
    "smittenkitchen.com",
    "saveur.com",
    "simplyrecipes.com",
    "thekitchn.com",
    "budgetbytes.com",
    "minimalistbaker.com",
    "recipetineats.com",
    "halfbakedharvest.com",
    "loveandlemons.com",
    "cookieandkate.com",
}

PERSONAL_SOURCE_TYPES: set[str] = {"manual", "url", "photo", "youtube", "ai", "seed"}

# Format: key -> (kcal_per_100g, protein_g, carbs_g, fat_g, food_class, piece_grams)
# food_class controls cup weight: "liquid"=240g, "oil"=218g, "flour"=125g, "leaf"=55g, "solid"=170g, "spice"=110g
_NUTRITION_TABLE: Dict[str, Tuple[float, float, float, float, str, float]] = {
    # Poultry & Meats
    "chicken breast": (165.0, 31.0, 0.0, 3.6, "solid", 175.0),
    "chicken thigh": (209.0, 26.0, 0.0, 10.9, "solid", 135.0),
    "chicken thighs": (209.0, 26.0, 0.0, 10.9, "solid", 135.0),
    "chicken drumstick": (172.0, 24.0, 0.0, 8.0, "solid", 110.0),
    "chicken wing": (203.0, 18.0, 0.0, 14.0, "solid", 85.0),
    "rotisserie chicken": (195.0, 27.0, 0.0, 9.0, "solid", 160.0),
    "ground chicken": (143.0, 17.4, 0.0, 8.1, "solid", 160.0),
    "chicken": (190.0, 27.0, 0.0, 8.5, "solid", 160.0),
    "ground turkey": (150.0, 19.6, 0.0, 7.7, "solid", 160.0),
    "turkey": (160.0, 29.0, 0.0, 4.0, "solid", 170.0),
    "duck breast": (202.0, 23.0, 0.0, 11.5, "solid", 190.0),
    "duck": (260.0, 21.0, 0.0, 19.0, "solid", 190.0),
    "ribeye": (291.0, 24.0, 0.0, 21.0, "solid", 250.0),
    "sirloin": (206.0, 27.0, 0.0, 10.0, "solid", 220.0),
    "flank steak": (192.0, 27.7, 0.0, 8.2, "solid", 220.0),
    "tenderloin": (218.0, 26.0, 0.0, 12.0, "solid", 200.0),
    "short rib": (295.0, 21.0, 0.0, 23.0, "solid", 230.0),
    "short ribs": (295.0, 21.0, 0.0, 23.0, "solid", 230.0),
    "brisket": (250.0, 25.0, 0.0, 16.0, "solid", 220.0),
    "ground beef": (254.0, 17.2, 0.0, 20.0, "solid", 170.0),
    "beef steak": (240.0, 26.0, 0.0, 14.5, "solid", 225.0),
    "steak": (240.0, 26.0, 0.0, 14.5, "solid", 225.0),
    "beef": (235.0, 25.0, 0.0, 14.0, "solid", 200.0),
    "pork chop": (215.0, 25.0, 0.0, 12.0, "solid", 180.0),
    "pork chops": (215.0, 25.0, 0.0, 12.0, "solid", 180.0),
    "pork tenderloin": (143.0, 26.0, 0.0, 3.5, "solid", 200.0),
    "ground pork": (263.0, 17.0, 0.0, 21.2, "solid", 170.0),
    "pork shoulder": (269.0, 19.0, 0.0, 21.0, "solid", 200.0),
    "pork belly": (518.0, 9.3, 0.0, 53.0, "solid", 120.0),
    "pork": (230.0, 24.0, 0.0, 14.0, "solid", 180.0),
    "bacon": (541.0, 37.0, 1.4, 42.0, "solid", 18.0),
    "pancetta": (470.0, 20.0, 0.0, 43.0, "solid", 20.0),
    "prosciutto": (252.0, 26.0, 0.0, 16.0, "solid", 20.0),
    "ham": (145.0, 21.0, 1.5, 5.5, "solid", 60.0),
    "italian sausage": (346.0, 14.0, 2.0, 31.0, "solid", 95.0),
    "chorizo": (455.0, 24.0, 2.0, 38.0, "solid", 85.0),
    "sausage": (325.0, 15.0, 2.0, 28.0, "solid", 90.0),
    "lamb chop": (282.0, 25.0, 0.0, 20.0, "solid", 130.0),
    "lamb": (258.0, 25.0, 0.0, 17.0, "solid", 180.0),
    "venison": (158.0, 30.0, 0.0, 3.2, "solid", 180.0),
    # Seafood
    "salmon": (208.0, 20.4, 0.0, 13.4, "solid", 170.0),
    "shrimp": (99.0, 24.0, 0.2, 0.3, "solid", 16.0),
    "prawns": (99.0, 24.0, 0.2, 0.3, "solid", 20.0),
    "cod": (82.0, 18.0, 0.0, 0.7, "solid", 170.0),
    "halibut": (111.0, 22.5, 0.0, 1.6, "solid", 170.0),
    "tilapia": (96.0, 20.0, 0.0, 1.7, "solid", 150.0),
    "tuna": (132.0, 28.0, 0.0, 1.3, "solid", 160.0),
    "scallops": (111.0, 20.5, 5.4, 0.8, "solid", 30.0),
    "crab": (97.0, 19.0, 0.0, 1.5, "solid", 120.0),
    "lobster": (89.0, 19.0, 0.0, 0.9, "solid", 150.0),
    "mussels": (86.0, 11.9, 3.7, 2.2, "solid", 18.0),
    "clams": (74.0, 12.8, 2.6, 1.0, "solid", 18.0),
    "anchovy": (210.0, 28.9, 0.0, 9.7, "solid", 5.0),
    "anchovies": (210.0, 28.9, 0.0, 9.7, "solid", 5.0),
    "fish": (115.0, 22.0, 0.0, 2.5, "solid", 165.0),
    # Plant Proteins & Tofu
    "tofu": (94.0, 10.0, 2.0, 5.3, "solid", 200.0),
    "tempeh": (193.0, 19.0, 9.4, 11.0, "solid", 160.0),
    "edamame": (121.0, 11.9, 8.9, 5.2, "solid", 155.0),
    "chickpeas": (164.0, 8.9, 27.4, 2.6, "solid", 165.0),
    "garbanzo": (164.0, 8.9, 27.4, 2.6, "solid", 165.0),
    "black beans": (132.0, 8.9, 23.7, 0.5, "solid", 170.0),
    "kidney beans": (127.0, 8.7, 22.8, 0.5, "solid", 170.0),
    "white beans": (139.0, 9.7, 25.0, 0.4, "solid", 170.0),
    "lentils": (116.0, 9.0, 20.1, 0.4, "solid", 190.0),
    "beans": (135.0, 8.8, 24.0, 0.6, "solid", 170.0),
    # Dairy & Eggs
    "butter": (717.0, 0.9, 0.1, 81.1, "oil", 14.2),
    "unsalted butter": (717.0, 0.9, 0.1, 81.1, "oil", 14.2),
    "ghee": (876.0, 0.0, 0.0, 99.5, "oil", 14.0),
    "heavy cream": (340.0, 2.8, 2.8, 36.1, "liquid", 240.0),
    "whipping cream": (340.0, 2.8, 2.8, 36.1, "liquid", 240.0),
    "half and half": (131.0, 3.0, 4.3, 11.5, "liquid", 240.0),
    "sour cream": (198.0, 2.4, 4.6, 19.4, "solid", 230.0),
    "creme fraiche": (315.0, 2.4, 2.8, 33.0, "solid", 230.0),
    "cream cheese": (342.0, 5.9, 4.1, 34.2, "solid", 226.0),
    "mascarpone": (429.0, 4.8, 3.5, 44.0, "solid", 226.0),
    "ricotta": (174.0, 11.3, 3.0, 13.0, "solid", 240.0),
    "cottage cheese": (98.0, 11.1, 3.4, 4.3, "solid", 225.0),
    "greek yogurt": (73.0, 9.9, 3.9, 1.9, "solid", 225.0),
    "yogurt": (61.0, 3.5, 4.7, 3.3, "liquid", 240.0),
    "buttermilk": (40.0, 3.3, 4.8, 0.9, "liquid", 240.0),
    "whole milk": (61.0, 3.2, 4.8, 3.3, "liquid", 244.0),
    "milk": (55.0, 3.3, 4.8, 2.5, "liquid", 244.0),
    "condensed milk": (321.0, 7.9, 54.4, 8.7, "liquid", 300.0),
    "coconut milk": (197.0, 2.0, 2.8, 21.3, "liquid", 240.0),
    "almond milk": (17.0, 0.6, 0.6, 1.2, "liquid", 240.0),
    "parmesan": (431.0, 38.5, 4.1, 28.6, "flour", 100.0),
    "parmigiano": (431.0, 38.5, 4.1, 28.6, "flour", 100.0),
    "pecorino": (387.0, 31.8, 3.6, 26.9, "flour", 100.0),
    "cheddar": (403.0, 24.9, 1.3, 33.1, "flour", 115.0),
    "mozzarella": (280.0, 27.5, 3.1, 17.1, "flour", 115.0),
    "gruyere": (413.0, 29.8, 0.4, 32.3, "flour", 115.0),
    "feta": (264.0, 14.2, 4.1, 21.3, "flour", 150.0),
    "goat cheese": (364.0, 21.6, 0.1, 29.8, "solid", 115.0),
    "blue cheese": (353.0, 21.4, 2.3, 28.7, "solid", 135.0),
    "cheese": (350.0, 24.0, 2.0, 27.0, "flour", 115.0),
    "egg yolk": (322.0, 15.9, 3.6, 26.5, "liquid", 17.0),
    "egg white": (52.0, 10.9, 0.7, 0.2, "liquid", 33.0),
    "egg": (143.0, 12.6, 0.7, 9.5, "liquid", 50.0),
    "eggs": (143.0, 12.6, 0.7, 9.5, "liquid", 50.0),
    # Oils & Condiments
    "olive oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "vegetable oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "canola oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "sesame oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "coconut oil": (862.0, 0.0, 0.0, 99.1, "oil", 14.0),
    "avocado oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "oil": (884.0, 0.0, 0.0, 100.0, "oil", 14.0),
    "mayonnaise": (680.0, 1.0, 0.6, 74.8, "solid", 220.0),
    "peanut butter": (588.0, 25.1, 19.6, 50.4, "solid", 258.0),
    "tahini": (595.0, 17.0, 21.2, 53.8, "solid", 240.0),
    "soy sauce": (53.0, 8.1, 4.9, 0.1, "liquid", 16.0),
    "tamari": (60.0, 10.5, 5.6, 0.1, "liquid", 16.0),
    "fish sauce": (35.0, 5.1, 3.6, 0.0, "liquid", 15.0),
    "worcestershire": (78.0, 0.0, 19.5, 0.0, "liquid", 15.0),
    "dijon": (66.0, 3.7, 5.8, 3.3, "solid", 15.0),
    "mustard": (66.0, 3.7, 5.8, 3.3, "solid", 15.0),
    "ketchup": (112.0, 1.7, 27.4, 0.1, "liquid", 17.0),
    "hot sauce": (20.0, 0.6, 3.6, 0.2, "liquid", 15.0),
    "vinegar": (20.0, 0.0, 0.9, 0.0, "liquid", 15.0),
    "miso": (199.0, 11.7, 26.5, 6.0, "solid", 18.0),
    "pesto": (420.0, 5.0, 6.0, 42.0, "solid", 220.0),
    "tomato paste": (82.0, 4.3, 18.9, 0.5, "solid", 16.0),
    "tomato sauce": (32.0, 1.6, 6.5, 0.2, "liquid", 245.0),
    "crushed tomatoes": (32.0, 1.6, 7.3, 0.3, "liquid", 245.0),
    "diced tomatoes": (21.0, 1.0, 4.6, 0.2, "liquid", 245.0),
    "white wine": (82.0, 0.1, 2.6, 0.0, "liquid", 240.0),
    "red wine": (85.0, 0.1, 2.6, 0.0, "liquid", 240.0),
    "wine": (83.0, 0.1, 2.6, 0.0, "liquid", 240.0),
    "mirin": (226.0, 0.3, 43.0, 0.0, "liquid", 18.0),
    "chicken broth": (15.0, 1.5, 0.8, 0.5, "liquid", 240.0),
    "chicken stock": (15.0, 1.5, 0.8, 0.5, "liquid", 240.0),
    "beef broth": (15.0, 2.0, 0.5, 0.3, "liquid", 240.0),
    "vegetable broth": (12.0, 0.5, 2.0, 0.2, "liquid", 240.0),
    "broth": (15.0, 1.5, 0.8, 0.4, "liquid", 240.0),
    "stock": (15.0, 1.5, 0.8, 0.4, "liquid", 240.0),
    # Grains, Pasta, Bread & Baking
    "all-purpose flour": (364.0, 10.3, 76.3, 1.0, "flour", 125.0),
    "flour": (364.0, 10.3, 76.3, 1.0, "flour", 125.0),
    "cornstarch": (381.0, 0.3, 91.3, 0.1, "flour", 128.0),
    "breadcrumbs": (395.0, 13.4, 72.0, 5.3, "flour", 110.0),
    "panko": (388.0, 12.0, 76.0, 2.0, "flour", 65.0),
    "oats": (389.0, 16.9, 66.3, 6.9, "flour", 85.0),
    "oatmeal": (389.0, 16.9, 66.3, 6.9, "flour", 85.0),
    "rice": (360.0, 6.6, 79.3, 0.6, "solid", 185.0),
    "quinoa": (368.0, 14.1, 64.2, 6.1, "solid", 170.0),
    "couscous": (376.0, 12.8, 77.4, 0.6, "solid", 173.0),
    "pasta": (371.0, 13.0, 74.7, 1.5, "flour", 110.0),
    "spaghetti": (371.0, 13.0, 74.7, 1.5, "flour", 110.0),
    "pappardelle": (371.0, 13.0, 74.7, 1.5, "flour", 110.0),
    "penne": (371.0, 13.0, 74.7, 1.5, "flour", 110.0),
    "macaroni": (371.0, 13.0, 74.7, 1.5, "flour", 110.0),
    "noodles": (365.0, 12.5, 73.0, 1.8, "flour", 110.0),
    "gnocchi": (160.0, 4.2, 33.0, 0.8, "solid", 150.0),
    "bread": (265.0, 9.0, 49.0, 3.2, "flour", 32.0),
    "baguette": (272.0, 9.5, 55.0, 1.5, "flour", 250.0),
    "sourdough": (260.0, 9.0, 50.0, 1.4, "flour", 45.0),
    "tortilla": (310.0, 8.2, 52.0, 7.5, "solid", 45.0),
    "tortillas": (310.0, 8.2, 52.0, 7.5, "solid", 45.0),
    "puff pastry": (558.0, 7.4, 45.6, 38.5, "solid", 250.0),
    "pie crust": (460.0, 5.2, 46.0, 28.5, "solid", 200.0),
    # Sugars, Chocolate & Nuts
    "brown sugar": (380.0, 0.1, 98.1, 0.0, "solid", 210.0),
    "powdered sugar": (389.0, 0.0, 99.8, 0.0, "flour", 120.0),
    "sugar": (387.0, 0.0, 100.0, 0.0, "solid", 200.0),
    "honey": (304.0, 0.3, 82.4, 0.0, "liquid", 21.0),
    "maple syrup": (260.0, 0.0, 67.0, 0.1, "liquid", 20.0),
    "chocolate": (546.0, 4.9, 61.0, 31.0, "solid", 170.0),
    "cocoa powder": (228.0, 19.6, 57.9, 13.7, "flour", 86.0),
    "almonds": (579.0, 21.2, 21.6, 49.9, "flour", 140.0),
    "walnuts": (654.0, 15.2, 13.7, 65.2, "flour", 120.0),
    "pecans": (691.0, 9.2, 13.9, 72.0, "flour", 110.0),
    "pine nuts": (673.0, 13.7, 13.1, 68.4, "flour", 135.0),
    "cashews": (553.0, 18.2, 30.2, 43.9, "flour", 135.0),
    "peanuts": (567.0, 25.8, 16.1, 49.2, "flour", 145.0),
    "sesame seeds": (573.0, 17.7, 23.4, 49.7, "spice", 9.0),
    # Produce & Vegetables & Fruits
    "potatoes": (77.0, 2.0, 17.5, 0.1, "solid", 175.0),
    "potato": (77.0, 2.0, 17.5, 0.1, "solid", 175.0),
    "sweet potato": (86.0, 1.6, 20.1, 0.1, "solid", 160.0),
    "sweet potatoes": (86.0, 1.6, 20.1, 0.1, "solid", 160.0),
    "onion": (40.0, 1.1, 9.3, 0.1, "solid", 150.0),
    "onions": (40.0, 1.1, 9.3, 0.1, "solid", 150.0),
    "shallot": (72.0, 2.5, 16.8, 0.1, "solid", 40.0),
    "shallots": (72.0, 2.5, 16.8, 0.1, "solid", 40.0),
    "garlic": (149.0, 6.4, 33.1, 0.5, "solid", 5.0),
    "carrot": (41.0, 0.9, 9.6, 0.2, "solid", 70.0),
    "carrots": (41.0, 0.9, 9.6, 0.2, "solid", 70.0),
    "celery": (14.0, 0.7, 3.0, 0.2, "solid", 45.0),
    "tomato": (18.0, 0.9, 3.9, 0.2, "solid", 125.0),
    "tomatoes": (18.0, 0.9, 3.9, 0.2, "solid", 125.0),
    "mushrooms": (22.0, 3.1, 3.3, 0.3, "leaf", 25.0),
    "mushroom": (22.0, 3.1, 3.3, 0.3, "leaf", 25.0),
    "bell pepper": (31.0, 1.0, 6.0, 0.3, "solid", 145.0),
    "broccoli": (34.0, 2.8, 6.6, 0.4, "leaf", 90.0),
    "broccolini": (35.0, 3.0, 6.5, 0.4, "leaf", 90.0),
    "cauliflower": (25.0, 1.9, 5.0, 0.3, "leaf", 100.0),
    "spinach": (23.0, 2.9, 3.6, 0.4, "leaf", 55.0),
    "kale": (35.0, 2.9, 4.4, 1.5, "leaf", 65.0),
    "cabbage": (25.0, 1.3, 5.8, 0.1, "leaf", 90.0),
    "zucchini": (17.0, 1.2, 3.1, 0.3, "solid", 180.0),
    "eggplant": (25.0, 1.0, 5.9, 0.2, "solid", 300.0),
    "asparagus": (20.0, 2.2, 3.9, 0.1, "solid", 18.0),
    "green beans": (31.0, 1.8, 7.0, 0.2, "solid", 110.0),
    "corn": (86.0, 3.3, 19.0, 1.2, "solid", 155.0),
    "peas": (81.0, 5.4, 14.5, 0.4, "solid", 145.0),
    "avocado": (160.0, 2.0, 8.5, 14.7, "solid", 150.0),
    "lemon": (29.0, 1.1, 9.3, 0.3, "liquid", 60.0),
    "lime": (30.0, 0.7, 10.5, 0.2, "liquid", 50.0),
    "apple": (52.0, 0.3, 13.8, 0.2, "solid", 180.0),
    "apples": (52.0, 0.3, 13.8, 0.2, "solid", 180.0),
    "banana": (89.0, 1.1, 22.8, 0.3, "solid", 120.0),
    "bananas": (89.0, 1.1, 22.8, 0.3, "solid", 120.0),
    "blueberries": (57.0, 0.7, 14.5, 0.3, "solid", 145.0),
    "strawberries": (32.0, 0.7, 7.7, 0.3, "solid", 150.0),
    "raisins": (299.0, 3.1, 79.2, 0.5, "solid", 145.0),
    "cranberries": (46.0, 0.5, 12.2, 0.1, "solid", 110.0),
    "olives": (115.0, 0.8, 6.3, 10.7, "solid", 5.0),
    "scallions": (32.0, 1.8, 7.3, 0.2, "leaf", 15.0),
    "green onion": (32.0, 1.8, 7.3, 0.2, "leaf", 15.0),
    "ginger": (80.0, 1.8, 17.8, 0.8, "spice", 25.0),
    "parsley": (36.0, 3.0, 6.3, 0.8, "leaf", 30.0),
    "cilantro": (23.0, 2.1, 3.7, 0.5, "leaf", 25.0),
    "basil": (23.0, 3.2, 2.7, 0.6, "leaf", 20.0),
}

_CUP_GRAMS_BY_CLASS: Dict[str, float] = {
    "liquid": 240.0,
    "oil": 218.0,
    "flour": 120.0,
    "leaf": 60.0,
    "spice": 110.0,
    "solid": 175.0,
}

_UNIT_GRAMS: Dict[str, float] = {
    "g": 1.0,
    "gram": 1.0,
    "grams": 1.0,
    "kg": 1000.0,
    "kilogram": 1000.0,
    "kilograms": 1000.0,
    "oz": 28.35,
    "ounce": 28.35,
    "ounces": 28.35,
    "lb": 453.6,
    "lbs": 453.6,
    "pound": 453.6,
    "pounds": 453.6,
    "tbsp": 15.0,
    "tbsps": 15.0,
    "tablespoon": 15.0,
    "tablespoons": 15.0,
    "tsp": 5.0,
    "tsps": 5.0,
    "teaspoon": 5.0,
    "teaspoons": 5.0,
    "ml": 1.0,
    "milliliter": 1.0,
    "milliliters": 1.0,
    "l": 1000.0,
    "liter": 1000.0,
    "liters": 1000.0,
    "pint": 473.0,
    "pints": 473.0,
    "quart": 946.0,
    "quarts": 946.0,
    "clove": 5.0,
    "cloves": 5.0,
    "can": 400.0,
    "cans": 400.0,
    "jar": 350.0,
    "slice": 30.0,
    "slices": 30.0,
    "stalk": 50.0,
    "stalks": 50.0,
    "bunch": 100.0,
    "bunches": 100.0,
    "sprig": 2.0,
    "sprigs": 2.0,
    "head": 450.0,
    "heads": 450.0,
    "package": 280.0,
    "pkg": 280.0,
    "pack": 280.0,
    "stick": 113.0,
    "sticks": 113.0,
    "pinch": 0.5,
    "dash": 0.5,
}

_IGNORE_NUTRITION_TERMS: set[str] = {
    "water",
    "ice",
    "salt",
    "kosher salt",
    "sea salt",
    "black pepper",
    "white pepper",
    "pepper",
    "bay leaf",
    "bay leaves",
    "cooking spray",
}

_WORD_TOKEN_RE = re.compile(r"[a-z]+")
_NUTRITION_KEYS_SORTED: List[str] = sorted(_NUTRITION_TABLE.keys(), key=len, reverse=True)

_PLACEHOLDER_IMAGE_PATTERNS: Tuple[str, ...] = (
    "og-default",
    "allrecipes.com/img/misc/",
    "no-image",
    "no_image",
    "nophoto",
    "placeholder-recipe",
    "default-recipe",
    "default_recipe",
)


def is_placeholder_image_url(url: str) -> bool:
    """Return True when an image URL is a known generic fallback/placeholder asset."""
    low = (url or "").strip().lower()
    if not low:
        return False
    return any(pat in low for pat in _PLACEHOLDER_IMAGE_PATTERNS)


def clean_image_url(url: str) -> str:
    """Return empty string for blank or generic placeholder image URLs."""
    cleaned = (url or "").strip()
    if not cleaned or is_placeholder_image_url(cleaned):
        return ""
    return cleaned


_CUISINE_TITLE_RULES: List[Tuple[str, str]] = [
    ("Italian", r"\b(?:italian|tuscan|sicilian|neapolitan|milanese|venetian|pasta|spaghetti|penne|rigatoni|fettuccine|linguine|tagliatelle|pappardelle|bucatini|ziti|ravioli|tortellini|manicotti|orzo|lasagn[ae]|gnocchi|risotto|rag[uù]|bolognese|carbonara|alfredo|marinara|arrabbiata|puttanesca|pesto|parmigian[ao]|cacciatore|marsala|piccata|saltimbocca|osso\s+buco|scaloppine|minestrone|ribollita|bruschetta|caprese|focaccia|ciabatta|stromboli|calzone|pizza|panini|panzanella|antipasto|carpaccio|tiramisu|panna\s+cotta|cannoli|biscotti|gelato|granita|affogato|zeppole|zabaglione|polenta|frittata|prosciutto|pancetta|mascarpone|ricotta|cacio\s+e\s+pepe|aglio\s+e\s+olio|amaretti|cioppino|florentine|fra\s+diavolo|primavera|scampi|tetrazzini)\b"),
    ("Mexican", r"\b(?:mexican|tex-?mex|oaxacan|yucatan|baja|tacos?|enchiladas?|quesadillas?|burritos?|chimichangas?|fajitas?|tamales?|tostadas?|gorditas?|sopes?|flautas?|taquitos?|nachos|guacamole|pico\s+de\s+gallo|salsa\s+verde|pozole|menudo|carnitas|carne\s+asada|barbacoa|al\s+pastor|birria|chilaquiles|huevos\s+rancheros|elote|esquites|ceviche|chiles?\s+rellenos?|chili\s+con\s+carne|tres\s+leches|churros?|sopaipillas?|horchata|margarita|queso|mole\s+(?:poblano|negro|sauce|chicken)|migas|tinga|cochinita|aguachile)\b"),
    ("French", r"\b(?:french|proven[cç]al|lyonnaise|normandy|alsatian|bourguignon|coq\s+au\s+vin|bouillabaisse|ratatouille|cassoulet|blanquette|pot-au-feu|confit|beurre\s+blanc|b[eé]arnaise|hollandaise|bordelaise|velout[eé]|demi-glace|gratin|dauphinoise|tartiflette|quiche|galette|cr[eê]pes?|souffl[eé]s?|ni[cç]oise|vichyssoise|french\s+onion|croque\s+(?:monsieur|madame)|tartine|brioche|croissants?|baguette|goug[eè]res|clafoutis|tarte\s+tatin|cr[eè]me\s+br[uû]l[eé]e|profiteroles?|[eé]clairs?|macarons?|madeleines?|financier|mille-?feuille|petits?\s+fours|terrine|rillettes?|p[aâ]t[eé]|meuni[eè]re|cordon\s+bleu|au\s+poivre|pistou|pissaladi[eè]re|brandade|b[eé]chamel|mousse\s+au\s+chocolat|chocolate\s+mousse)\b"),
    ("Japanese", r"\b(?:japanese|teriyaki|miso|ramen|udon|soba|sushi|sashimi|maki|nigiri|onigiri|tempura|tonkatsu|katsu|katsudon|oyakodon|gyudon|donburi|yakitori|okonomiyaki|takoyaki|gyoza|edamame|sukiyaki|shabu-?shabu|nikujaga|karaage|tataki|ponzu|yuzu|matcha|mochi|dorayaki|dashi|furikake|unagi|hibachi|teppanyaki|bento|wasabi|nori|tamago|chawanmushi)\b"),
    ("Chinese", r"\b(?:chinese|cantonese|szechuan|sichuan|hunan|shanghai|peking|mandarin|stir-?fry|kung\s+pao|general\s+tso|orange\s+chicken|sweet\s+and\s+sour|sesame\s+chicken|cashew\s+chicken|moo\s+shu|mu\s+shu|lo\s+mein|chow\s+mein|chow\s+fun|dan\s+dan|fried\s+rice|dim\s+sum|wontons?|potstickers?|dumplings?|char\s+siu|mapo|hot\s+and\s+sour|egg\s+drop|spring\s+rolls?|egg\s+rolls?|scallion\s+pancakes?|congee|hoisin|five-?spice|chop\s+suey|mongolian\s+beef|beef\s+and\s+broccoli|bao)\b"),
    ("Thai", r"\b(?:thai|pad\s+thai|pad\s+see\s+ew|pad\s+kee\s+mao|drunken\s+noodles|panang|massaman|green\s+curry|red\s+curry|yellow\s+curry|tom\s+yum|tom\s+kha|larb|laab|som\s+tum|papaya\s+salad|satay|khao\s+soi|nam\s+prik)\b"),
    ("Indian", r"\b(?:indian|punjabi|kerala|goan|tandoori|tikka|masala|garam\s+masala|biryani|pulao|curry|curried|dal|dhal|daal|chana|palak|saag|paneer|vindaloo|korma|rogan\s+josh|butter\s+chicken|makhani|samosas?|pakoras?|bhaji|dosa|idli|naan|roti|chapati|paratha|puri|raita|chutney|kheer|gulab\s+jamun|lassi|aloo|mattar|matar|keema|madras|bhuna|jalfrezi|mulligatawny)\b"),
    ("Korean", r"\b(?:korean|kimchi|kimchee|bulgogi|bibimbap|japchae|gochujang|galbi|kalbi|samgyeopsal|tteokbokki|jjigae|sundubu|dakgalbi|pajeon|banchan|kimbap|gimbap|gochugaru)\b"),
    ("Vietnamese", r"\b(?:vietnamese|ph[oở]|b[aá]nh\s+m[iì]|b[uú]n\s+ch[aả]|nuoc\s+cham|summer\s+rolls?|goi\s+cuon|cha\s+gio|lemongrass\s+(?:pork|chicken|beef|tofu))\b"),
    ("Greek", r"\b(?:greek|tzatziki|spanakopita|tiropita|moussaka|pastitsio|souvlaki|gyros?|dolmas?|dolmades|avgolemono|saganaki|taramasalata|skordalia|baklava|loukoumades|horiatiki|kleftiko|stifado|fasolada)\b"),
    ("Middle Eastern", r"\b(?:middle\s+eastern|lebanese|levantine|turkish|persian|iranian|moroccan|israeli|syrian|egyptian|shawarma|falafel|hummus|baba\s+ghanoush|tabbouleh|tabouli|fattoush|shakshuka|kebabs?|kabobs?|kibbeh|kafta|kofta|labneh|za'?atar|tahini|sumac|harissa|tagine|tajine|couscous|mujadara|mansaf|b[oö]rek|pide|lahmacun|muhammara|dukkah|ras\s+el\s+hanout|bastilla)\b"),
    ("Mediterranean", r"\b(?:mediterranean|halloumi|tapenade|romesco|caponata|stuffed\s+grape\s+leaves)\b"),
    ("Spanish", r"\b(?:spanish|catalan|basque|andalusian|galician|paella|gazpacho|salmorejo|tapas|patatas\s+bravas|tortilla\s+espa[nñ]ola|gambas\s+al\s+ajillo|alb[oó]ndigas|croquetas|jam[oó]n|manchego|sangria|fabada|zarzuela|empanadas?|chorizo|sofrito|pisto|crema\s+catalana|flan)\b"),
    ("Cajun", r"\b(?:cajun|creole|louisiana|new\s+orleans|gumbo|jambalaya|[eé]touff[eé]e|dirty\s+rice|red\s+beans\s+and\s+rice|muffuletta|po'?\s*boy|beignets?|blackened|crawfish|boudin|maque\s+choux|andouille)\b"),
    ("British", r"\b(?:british|english|scottish|irish|welsh|yorkshire\s+pudding|shepherd'?s\s+pie|cottage\s+pie|fish\s+and\s+chips|bangers\s+and\s+mash|toad\s+in\s+the\s+hole|beef\s+wellington|cornish\s+pasty|scotch\s+egg|ploughman|scones?|crumpets?|sticky\s+toffee|eton\s+mess|trifle|banoffee|victoria\s+sponge|bakewell|lemon\s+curd|mince\s+pies?|christmas\s+(?:pudding|cake|pie)|bubble\s+and\s+squeak|colcannon|boxty|soda\s+bread|irish\s+stew|haggis|cullen\s+skink|welsh\s+rarebit|shortbread|flapjacks?|treacle|spotted\s+dick|clotted\s+cream|piccalilli|coronation\s+chicken|kedgeree|hot\s+cross\s+buns?)\b"),
    ("German", r"\b(?:german|bavarian|austrian|swiss|schnitzel|bratwurst|sauerbraten|sp[aä]tzle|spaetzle|rouladen|strudel|black\s+forest|pretzels?|kartoffelsalat|sauerkraut|kn[oö]del|currywurst|stollen|lebkuchen|fondue|raclette|r[oö]sti)\b"),
    ("European", r"\b(?:pierogi|borscht|stroganoff|goulash|paprikash|kielbasa|kolache|challah|latkes?|matzo|babka|rugelach|blintz|kugel|knish|polish|hungarian|russian|ukrainian|swedish|danish|norwegian|dutch|belgian|portuguese)\b"),
    ("Caribbean", r"\b(?:caribbean|jamaican|cuban|puerto\s+rican|haitian|trinidadian|jerk\s+(?:chicken|pork|shrimp|seasoning|sauce|rub)|plantains?|tostones|mofongo|ropa\s+vieja|mojo\s+pork|cuban\s+sandwich|arroz\s+con\s+pollo|rice\s+and\s+peas|callaloo|oxtail|pikliz|pernil)\b"),
    ("African", r"\b(?:african|ethiopian|nigerian|ghanaian|senegalese|south\s+african|jollof|injera|berbere|doro\s+wat|suya|bobotie|bunny\s+chow|peri-?peri|piri-?piri|egusi|fufu|shito|yassa|chakalaka|boerewors|malva\s+pudding)\b"),
    ("Latin American", r"\b(?:latin\s+american|brazilian|peruvian|argentin(?:ian|e)|colombian|venezuelan|chilean|chimichurri|feijoada|pao\s+de\s+queijo|moqueca|brigadeiro|lomo\s+saltado|aji\s+verde|arepas?|pupusas?|cachapa|asado|alfajores|dulce\s+de\s+leche)\b"),
    ("American", r"\b(?:american|southern|texan|new\s+england|midwest|hawaiian|bbq|barbecue|barbeque|buffalo\s+(?:wings?|chicken|dip|sauce)|mac\s+(?:and|&|n)\s+cheese|macaroni\s+and\s+cheese|meatloaf|pot\s+roast|pulled\s+pork|brisket|cornbread|biscuits?\s+and\s+gravy|fried\s+chicken|chicken\s+fried|chicken\s+and\s+dumplings|pot\s+pie|peach\s+cobbler|berry\s+cobbler|chili|sloppy\s+joes?|cheeseburgers?|hamburgers?|burgers?|hot\s+dogs?|corn\s+dogs?|cheesesteak|reuben|club\s+sandwich|blt|lobster\s+roll|clam\s+chowder|corn\s+chowder|crab\s+cakes?|coleslaw|potato\s+salad|deviled\s+eggs|baked\s+beans|casserole|tater\s+tots?|pecan\s+pie|key\s+lime\s+pie|pumpkin\s+pie|apple\s+pie|apple\s+crisp|banana\s+bread|zucchini\s+bread|brownies?|chocolate\s+chip\s+cookies?|snickerdoodles?|blondies?|s'?mores|peanut\s+butter|cheesecake|red\s+velvet|funnel\s+cake|pancakes?|waffles?|french\s+toast|hash\s+browns?|grits|hush\s*puppies|succotash|thanksgiving|fourth\s+of\s+july|memorial\s+day|super\s+bowl|tailgat|comfort\s+food|ranch\s+dressing|tri-?tip|grilled\s+cheese|tuna\s+melt|patty\s+melt|monte\s+cristo|cobb\s+salad|waldorf|caesar\s+salad|ambrosia|fudge|whoopie\s+pie|poke\s+bowl|loco\s+moco|sliders?)\b"),
]
_CUISINE_TITLE_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (label, re.compile(pattern, re.IGNORECASE)) for label, pattern in _CUISINE_TITLE_RULES
]

_CUISINE_INGREDIENT_RAW: Dict[str, List[Tuple[str, int]]] = {
    "Italian": [
        (r"\b(?:parmigiano-reggiano|san\s+marzano|arborio|guanciale|mascarpone|marinara|italian\s+sausage|italian\s+seasoning|tortellini|ravioli|lasagna\s+noodles?)\b", 3),
        (r"\b(?:parmesan|pecorino|mozzarella|ricotta|prosciutto|pancetta|pesto|gnocchi|polenta|provolone|fontina|gorgonzola|marsala|balsamic|oregano|basil|spaghetti|fettuccine|penne|rigatoni|linguine|orzo)\b", 1),
    ],
    "Mexican": [
        (r"\b(?:masa\s+harina|cotija|queso\s+fresco|enchilada\s+sauce|taco\s+seasoning|tomatillos?|refried\s+beans)\b", 3),
        (r"\b(?:tortillas?|jalape[nñ]os?|cilantro|lime\s+juice|cumin|salsa|black\s+beans|pinto\s+beans|chipotle|poblano|serrano|monterey\s+jack|pepper\s+jack|green\s+chiles?|rotel|ancho|guajillo|adobo)\b", 1),
    ],
    "Japanese": [
        (r"\b(?:dashi|miso\s+paste|white\s+miso|red\s+miso|ponzu|katsuobushi|kombu|furikake|teriyaki\s+sauce)\b", 3),
        (r"\b(?:mirin|sake|miso|nori|wasabi|panko|udon|soba|ramen|edamame|yuzu|matcha|tamari|rice\s+vinegar)\b", 1),
    ],
    "Chinese": [
        (r"\b(?:hoisin|oyster\s+sauce|shaoxing|five-?spice|sichuan\s+peppercorn|szechuan|black\s+bean\s+sauce|wonton\s+wrappers?|dumpling\s+wrappers?)\b", 3),
        (r"\b(?:soy\s+sauce|sesame\s+oil|scallions?|green\s+onions?|bok\s+choy|water\s+chestnuts?|bamboo\s+shoots?|bean\s+sprouts?|rice\s+wine|chili\s+garlic\s+sauce)\b", 1),
    ],
    "Thai": [
        (r"\b(?:red\s+curry\s+paste|green\s+curry\s+paste|yellow\s+curry\s+paste|kaffir\s+lime|galangal|thai\s+basil)\b", 3),
        (r"\b(?:fish\s+sauce|coconut\s+milk|lemongrass|tamarind|thai\s+chili|rice\s+noodles|sweet\s+chili\s+sauce)\b", 1),
    ],
    "Indian": [
        (r"\b(?:garam\s+masala|curry\s+powder|curry\s+leaves|paneer|tandoori|asafoetida|mango\s+chutney|naan|madras\s+curry)\b", 3),
        (r"\b(?:turmeric|cardamom|coriander|cumin|ghee|basmati|chickpeas|lentils|fenugreek)\b", 1),
    ],
    "Korean": [
        (r"\b(?:gochujang|gochugaru|kimchi|doenjang|korean\s+chili)\b", 3),
        (r"\b(?:sesame\s+oil|soy\s+sauce|scallions?)\b", 1),
    ],
    "French": [
        (r"\b(?:herbes\s+de\s+provence|cr[eè]me\s+fra[iî]che|bouquet\s+garni)\b", 3),
        (r"\b(?:shallots?|dijon|tarragon|gruy[eè]re|brie|camembert|roquefort|cognac|armagnac|calvados|grand\s+marnier|duck\s+fat|puff\s+pastry)\b", 1),
    ],
    "Greek": [
        (r"\b(?:tzatziki|kalamata|phyllo\s+dough|filo\s+pastry)\b", 3),
        (r"\b(?:feta|oregano|dill|greek\s+yogurt|ouzo|grape\s+leaves)\b", 1),
    ],
    "Middle Eastern": [
        (r"\b(?:tahini|za'?atar|sumac|harissa|pomegranate\s+molasses|ras\s+el\s+hanout|labneh|baharat)\b", 3),
        (r"\b(?:cardamom|rose\s+water|orange\s+blossom|couscous|bulgur|freekeh|preserved\s+lemon|pine\s+nuts)\b", 1),
    ],
    "Cajun": [
        (r"\b(?:andouille|cajun\s+seasoning|creole\s+seasoning|fil[eé]\s+powder)\b", 3),
        (r"\b(?:okra|crawfish|tasso)\b", 1),
    ],
    "British": [
        (r"\b(?:caster\s+sugar|double\s+cream|single\s+cream|muscovado|golden\s+syrup|self-raising\s+flour|clotted\s+cream|suet|sausagemeat|marmite)\b", 3),
        (r"\b(?:plain\s+flour|demerara|stilton|courgette|aubergine|icing\s+sugar|strong\s+white\s+flour|treacle)\b", 1),
    ],
    "American": [
        (r"\b(?:bbq\s+sauce|barbecue\s+sauce|ranch\s+dressing|ranch\s+seasoning|bisquick|velveeta|cool\s+whip|graham\s+cracker|liquid\s+smoke|buffalo\s+sauce|cream\s+of\s+(?:mushroom|chicken|celery))\b", 3),
        (r"\b(?:cheddar|buttermilk|cornmeal|ketchup|mayonnaise|worcestershire|maple\s+syrup|bourbon|peanut\s+butter|cream\s+cheese|marshmallows?|sour\s+cream|evaporated\s+milk|condensed\s+milk|shortening|crisco|yellow\s+mustard)\b", 1),
    ],
}
_CUISINE_INGREDIENT_RULES: Dict[str, List[Tuple[re.Pattern[str], int]]] = {
    label: [(re.compile(pat, re.IGNORECASE), weight) for pat, weight in rules]
    for label, rules in _CUISINE_INGREDIENT_RAW.items()
}


def _lookup_food(item_lower: str) -> Optional[Tuple[float, float, float, float, str, float]]:
    if not item_lower or item_lower in _IGNORE_NUTRITION_TERMS:
        return None
    words = _WORD_TOKEN_RE.findall(item_lower)
    if not words:
        return None
    # Try exact n-gram lookups (3, 2, 1 words) before scanning longer table keys
    for n in (3, 2, 1):
        if len(words) < n:
            continue
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i : i + n])
            if phrase in _IGNORE_NUTRITION_TERMS:
                return None
            hit = _NUTRITION_TABLE.get(phrase)
            if hit is not None:
                return hit
    for key in _NUTRITION_KEYS_SORTED:
        if key in item_lower:
            return _NUTRITION_TABLE[key]
    return None


def _grams_for_ingredient(amount: Optional[float], unit: str, food_class: str, piece_grams: float) -> float:
    qty = float(amount) if amount is not None and amount > 0 else 1.0
    qty = min(qty, 50.0) if not unit else min(qty, 5000.0)
    u = (unit or "").strip().lower().rstrip(".")
    if not u:
        return qty * piece_grams
    if u in ("cup", "cups", "c"):
        return qty * _CUP_GRAMS_BY_CLASS.get(food_class, 175.0)
    if u in _UNIT_GRAMS:
        return qty * _UNIT_GRAMS[u]
    return qty * piece_grams


def estimate_nutrition_offline(
    ingredients: List[Dict[str, Any]],
    servings: int = 4,
) -> Optional[Dict[str, int]]:
    """Estimate per-serving calories and macros offline from USDA-backed food density tables."""
    if not ingredients:
        return None
    total_cal = 0.0
    total_prot = 0.0
    total_carb = 0.0
    total_fat = 0.0
    matched = 0

    for ing in ingredients:
        if not isinstance(ing, dict):
            continue
        item_name = str(ing.get("item") or "").strip().lower()
        if not item_name or ing.get("optional"):
            continue
        food = _lookup_food(item_name)
        if food is None:
            continue
        kcal_100, p_100, c_100, f_100, food_class, piece_grams = food
        grams = _grams_for_ingredient(ing.get("amount"), str(ing.get("unit") or ""), food_class, piece_grams)
        # Sanity cap per ingredient line at 2.5 kg so outlier parse typos don't distort meal totals
        grams = min(grams, 2500.0)
        factor = grams / 100.0
        total_cal += kcal_100 * factor
        total_prot += p_100 * factor
        total_carb += c_100 * factor
        total_fat += f_100 * factor
        matched += 1

    if matched == 0 or total_cal <= 0:
        return None

    srv = max(1, min(24, int(servings or 4)))
    per_cal = total_cal / srv
    per_prot = total_prot / srv
    per_carb = total_carb / srv
    per_fat = total_fat / srv

    clamped_cal = max(40.0, min(2500.0, per_cal))
    scale = clamped_cal / per_cal if per_cal > 0 else 1.0
    return {
        "calories": int(round(clamped_cal)),
        "protein_g": max(0, int(round(per_prot * scale))),
        "carbs_g": max(0, int(round(per_carb * scale))),
        "fat_g": max(0, int(round(per_fat * scale))),
    }


def extract_source_domain(source_url: str, subtitle: str = "") -> str:
    url = (source_url or "").strip()
    if url:
        try:
            host = (urlparse(url).hostname or "").strip().lower()
            if host.startswith("www."):
                host = host[4:]
            if host:
                return host
        except Exception:
            pass
    sub = (subtitle or "").strip().lower()
    if sub:
        first_tok = sub.split("·")[0].strip().split()[0]
        if "." in first_tok and not first_tok.startswith(".") and " " not in first_tok and len(first_tok) <= 60:
            return first_tok[4:] if first_tok.startswith("www.") else first_tok
    return ""


def normalize_category(category: str, title: str = "", tags: Optional[List[str]] = None) -> str:
    raw = (category or "").strip()
    low = raw.lower()
    valid = {"Dinner", "Lunch", "Breakfast", "Side", "Sauce", "Dessert"}
    if raw in valid:
        return raw

    blob = f"{low} {' '.join(str(t).lower() for t in (tags or []))} {(title or '').lower()}"
    if any(k in blob for k in ("cake", "cookie", "brownie", "pie", "tart", "pudding", "ice cream", "sorbet", "dessert", "cupcake", "muffin", "cheesecake", "fudge", "sweet")):
        if "pot pie" not in blob and "shepherd" not in blob and "meatloaf" not in blob and "sweet potato" not in blob:
            return "Dessert"
    if any(k in low for k in ("sauce", "dressing", "marinade", "dip", "salsa", "condiment", "gravy", "glaze", "pesto", "aioli", "jam", "relish")):
        return "Sauce"
    if any(k in low for k in ("breakfast", "brunch", "pancake", "waffle", "omelet", "frittata", "granola", "oatmeal", "egg")):
        return "Breakfast"
    if any(k in low for k in ("salad", "sandwich", "wrap", "panini", "burger", "lunch", "soup", "chowder")):
        return "Lunch"
    if any(k in low for k in ("side", "vegetable", "appetizer", "starter", "snack", "bread", "roll", "biscuit")):
        return "Side"
    return "Dinner"


_CUISINE_REGION_MAP: Dict[str, str] = {
    "unknown": "",
    "none": "",
    "n/a": "",
    "american_region": "American",
    "north american": "American",
    "american": "American",
    "asian": "Asian",
    "european": "European",
    "british": "British",
    "mediterranean": "Mediterranean",
    "middle eastern": "Middle Eastern",
    "african": "African",
    "latin american": "Latin American",
    "latin": "Latin American",
}


def _extract_ingredient_text(ingredients: Optional[List[Any]]) -> str:
    if not ingredients:
        return ""
    parts: List[str] = []
    for ing in ingredients:
        if isinstance(ing, dict):
            nm = str(ing.get("item") or ing.get("name") or "").strip()
        else:
            nm = str(ing or "").strip()
        if nm:
            parts.append(nm)
    return " ".join(parts)


def normalize_cuisine(
    cuisine: str,
    title: str = "",
    tags: Optional[List[str]] = None,
    *,
    ingredients: Optional[List[Any]] = None,
    source_domain: str = "",
) -> str:
    raw = (cuisine or "").strip()
    low = raw.lower()
    cleaned = _CUISINE_REGION_MAP.get(low, raw.title() if raw and raw == low else raw)
    if cleaned and cleaned not in ("European", "Asian", "American", ""):
        return cleaned

    blob = f"{title or ''} {' '.join(str(t) for t in (tags or []))}".strip()
    if blob:
        for label, pat in _CUISINE_TITLE_PATTERNS:
            if pat.search(blob):
                if cleaned == "" or label not in ("European", "Asian", "American"):
                    return label

    if cleaned == "" and ingredients:
        ing_text = _extract_ingredient_text(ingredients)
        if ing_text:
            best_label = ""
            best_score = 0
            for label, rules in _CUISINE_INGREDIENT_RULES.items():
                score = 0
                for pat, weight in rules:
                    hits = {m.group(0).lower() for m in pat.finditer(ing_text)}
                    score += len(hits) * weight
                if score > best_score:
                    best_score = score
                    best_label = label
            if best_score >= 3 and best_label:
                return best_label

    if cleaned == "" and (source_domain or "").strip().lower() == "bbcgoodfood.com":
        return "British"

    return cleaned


def _dedupe_rank_tuple(row: sqlite3.Row) -> Tuple[int, int, int, int, int, int, int]:
    stype = str(row["source_type"] or "")
    sdomain = str(row["source_domain"] or "")
    steps_len = len(str(row["steps_json"] or ""))
    return (
        1 if int(row["favorite"] or 0) else 0,
        1 if int(row["cook_count"] or 0) > 0 else 0,
        1 if stype in PERSONAL_SOURCE_TYPES else 0,
        1 if sdomain in EDITORIAL_DOMAINS else 0,
        1 if str(row["image_url"] or "").strip() else 0,
        steps_len,
        -int(row["id"]),
    )


def run_vault_enrichment(
    conn: sqlite3.Connection,
    *,
    compute_nutrition: bool = True,
    normalize_taxonomy: bool = True,
    deduplicate: bool = False,
    rebuild_index: bool = True,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    scanned = 0
    nutrition_populated = 0
    taxonomy_cleaned = 0
    placeholders_cleared = 0
    duplicates_removed = 0

    if compute_nutrition or normalize_taxonomy:
        last_id = 0
        chunk_size = 4000
        update_sql = """
            UPDATE chef_recipes
            SET category = ?, cuisine = ?, source_domain = ?, image_url = ?,
                calories = ?, protein_g = ?, carbs_g = ?, fat_g = ?
            WHERE id = ?
        """
        while True:
            rows = conn.execute(
                """
                SELECT id, title, subtitle, cuisine, category, servings,
                       ingredients_json, tags_json, calories, protein_g, carbs_g, fat_g,
                       source_url, source_domain, image_url
                FROM chef_recipes
                WHERE id > ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (last_id, chunk_size),
            ).fetchall()
            if not rows:
                break

            updates: List[Tuple[Any, ...]] = []
            for row in rows:
                last_id = int(row["id"])
                scanned += 1
                old_cat = str(row["category"] or "Dinner")
                old_cuis = str(row["cuisine"] or "")
                old_dom = str(row["source_domain"] or "")
                old_img = str(row["image_url"] or "")
                cal = row["calories"]
                prot = row["protein_g"]
                carbs = row["carbs_g"]
                fat = row["fat_g"]

                new_cat, new_cuis, new_dom, new_img = old_cat, old_cuis, old_dom, old_img
                changed = False

                try:
                    ings = json.loads(row["ingredients_json"] or "[]")
                except Exception:
                    ings = []

                if normalize_taxonomy:
                    try:
                        tags = json.loads(row["tags_json"] or "[]")
                    except Exception:
                        tags = []
                    new_dom = old_dom or extract_source_domain(str(row["source_url"] or ""), str(row["subtitle"] or ""))
                    new_cat = normalize_category(old_cat, str(row["title"] or ""), tags)
                    new_cuis = normalize_cuisine(
                        old_cuis,
                        str(row["title"] or ""),
                        tags,
                        ingredients=ings,
                        source_domain=new_dom,
                    )
                    new_img = clean_image_url(old_img)
                    if new_img != old_img:
                        placeholders_cleared += 1
                    if new_cat != old_cat or new_cuis != old_cuis or new_dom != old_dom or new_img != old_img:
                        taxonomy_cleaned += 1
                        changed = True

                if compute_nutrition and cal is None:
                    est = estimate_nutrition_offline(ings, int(row["servings"] or 4))
                    if est:
                        cal = est["calories"]
                        prot = est["protein_g"] if prot is None else prot
                        carbs = est["carbs_g"] if carbs is None else carbs
                        fat = est["fat_g"] if fat is None else fat
                        nutrition_populated += 1
                        changed = True

                if changed:
                    updates.append((new_cat, new_cuis, new_dom, new_img, cal, prot, carbs, fat, int(row["id"])))

            if updates:
                conn.executemany(update_sql, updates)
                conn.commit()
    else:
        scanned = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])

    if deduplicate:
        rows = conn.execute(
            """
            SELECT id, LOWER(TRIM(title)) AS tkey, favorite, cook_count,
                   source_type, source_domain, image_url, steps_json
            FROM chef_recipes
            """
        ).fetchall()
        by_title: Dict[str, List[sqlite3.Row]] = {}
        for r in rows:
            tk = str(r["tkey"] or "")
            if tk:
                by_title.setdefault(tk, []).append(r)

        delete_ids: List[int] = []
        for group in by_title.values():
            if len(group) <= 1:
                continue
            group.sort(key=_dedupe_rank_tuple, reverse=True)
            for loser in group[1:]:
                if int(loser["favorite"] or 0) or int(loser["cook_count"] or 0) > 0:
                    continue
                delete_ids.append(int(loser["id"]))

        for idx in range(0, len(delete_ids), 500):
            batch = delete_ids[idx : idx + 500]
            placeholders = ",".join("?" for _ in batch)
            conn.execute(f"DELETE FROM chef_recipes WHERE id IN ({placeholders})", batch)
            conn.commit()
            duplicates_removed += len(batch)

    indexed_recipes = 0
    if rebuild_index:
        from .search_engine import rebuild_search_indexes

        indexed_recipes = rebuild_search_indexes(conn)
    else:
        indexed_recipes = int(conn.execute("SELECT COUNT(*) FROM chef_recipes_fts").fetchone()[0])

    duration_ms = int(round((time.perf_counter() - t0) * 1000))
    return {
        "recipes_scanned": scanned,
        "nutrition_populated": nutrition_populated,
        "taxonomy_cleaned": taxonomy_cleaned,
        "placeholders_cleared": placeholders_cleared,
        "duplicates_removed": duplicates_removed,
        "indexed_recipes": indexed_recipes,
        "duration_ms": duration_ms,
    }
