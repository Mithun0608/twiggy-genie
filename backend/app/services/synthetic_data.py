"""Generate deterministic, explicitly synthetic catalog and evaluation data."""

import csv
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

DATASET_NAME = "twiggy-synthetic-development-v1"
SOURCE_TYPE = "synthetic"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic_development"


@dataclass(frozen=True)
class City:
    name: str
    latitude: Decimal
    longitude: Decimal
    neighborhoods: tuple[str, ...]


@dataclass(frozen=True)
class Recipe:
    name: str
    dietary_classification: str
    jain_friendly: bool
    spice_level: str
    allergens: tuple[str, ...]
    preparation_time_minutes: int
    price: Decimal


CITIES = (
    City("Mumbai", Decimal("19.076000"), Decimal("72.877700"), ("Bandra", "Andheri", "Powai", "Dadar", "Fort")),
    City("Delhi", Decimal("28.613900"), Decimal("77.209000"), ("Hauz Khas", "Dwarka", "Saket", "Karol Bagh", "Rohini")),
    City("Bengaluru", Decimal("12.971600"), Decimal("77.594600"), ("Indiranagar", "Jayanagar", "Whitefield", "Koramangala", "Malleshwaram")),
    City("Hyderabad", Decimal("17.385000"), Decimal("78.486700"), ("Banjara Hills", "Madhapur", "Kondapur", "Himayatnagar", "Gachibowli")),
    City("Chennai", Decimal("13.082700"), Decimal("80.270700"), ("Adyar", "Anna Nagar", "Mylapore", "Velachery", "T. Nagar")),
    City("Pune", Decimal("18.520400"), Decimal("73.856700"), ("Kothrud", "Viman Nagar", "Koregaon Park", "Baner", "Shivajinagar")),
)


def _recipe(
    name: str,
    diet: str,
    price: str,
    *,
    allergens: tuple[str, ...] = (),
    jain: bool = False,
    spice: str = "medium",
    minutes: int = 20,
) -> Recipe:
    # Project policy treats egg-containing food separately from vegetarian
    # food; keep menu labels consistent with the declared allergen list.
    if diet == "vegetarian" and "egg" in allergens:
        diet = "eggetarian"
    return Recipe(
        name=name,
        dietary_classification=diet,
        jain_friendly=jain,
        spice_level=spice,
        allergens=allergens,
        preparation_time_minutes=minutes,
        price=Decimal(price),
    )


MENUS: dict[str, tuple[Recipe, ...]] = {
    "North Indian": (
        _recipe("Paneer Tikka", "vegetarian", "260", allergens=("milk",), minutes=25),
        _recipe("Dal Tadka", "vegetarian", "190", allergens=("milk",), minutes=22),
        _recipe("Chana Masala", "vegetarian", "180", minutes=24),
        _recipe("Vegetable Pulao", "vegetarian", "210", allergens=("milk",), minutes=20),
        _recipe("Moong Dal Khichdi", "vegetarian", "170", allergens=("milk",), jain=True, spice="mild", minutes=25),
        _recipe("Palak Paneer", "vegetarian", "240", allergens=("milk",), minutes=25),
        _recipe("Aloo Gobi", "vegetarian", "190", allergens=("milk",), minutes=23),
        _recipe("Butter Chicken", "non_vegetarian", "330", allergens=("milk",), minutes=30),
        _recipe("Chicken Tikka", "non_vegetarian", "310", allergens=("milk",), spice="hot", minutes=28),
        _recipe("Chicken Biryani", "non_vegetarian", "290", minutes=35),
        _recipe("Lamb Rogan Josh", "non_vegetarian", "390", allergens=("milk",), spice="hot", minutes=40),
        _recipe("Egg Curry", "non_vegetarian", "220", allergens=("egg",), minutes=24),
        _recipe("Fish Curry", "non_vegetarian", "340", allergens=("fish",), spice="hot", minutes=32),
    ),
    "South Indian": (
        _recipe("Masala Dosa", "vegetarian", "150", minutes=18),
        _recipe("Plain Idli", "vegetarian", "100", jain=True, spice="mild", minutes=15),
        _recipe("Lemon Rice", "vegetarian", "140", allergens=("peanuts",), jain=True, spice="mild", minutes=18),
        _recipe("Ven Pongal", "vegetarian", "155", allergens=("milk",), jain=True, spice="mild", minutes=20),
        _recipe("Sambar Rice", "vegetarian", "165", minutes=22),
        _recipe("Tomato Uttapam", "vegetarian", "160", minutes=20),
        _recipe("Vegetable Upma", "vegetarian", "130", allergens=("wheat",), minutes=18),
        _recipe("Chicken Chettinad", "non_vegetarian", "320", spice="hot", minutes=32),
        _recipe("Pepper Chicken", "non_vegetarian", "310", spice="hot", minutes=28),
        _recipe("Egg Dosa", "non_vegetarian", "170", allergens=("egg",), minutes=18),
        _recipe("Prawn Roast", "non_vegetarian", "380", allergens=("shellfish",), spice="hot", minutes=30),
        _recipe("South Indian Fish Curry", "non_vegetarian", "350", allergens=("fish",), spice="hot", minutes=32),
        _recipe("Chicken Biryani", "non_vegetarian", "290", minutes=35),
    ),
    "Indo-Chinese": (
        _recipe("Vegetable Fried Rice", "vegetarian", "190", allergens=("soy",), minutes=20),
        _recipe("Chilli Paneer", "vegetarian", "250", allergens=("milk", "soy"), spice="hot", minutes=24),
        _recipe("Vegetable Hakka Noodles", "vegetarian", "200", allergens=("wheat", "soy"), minutes=22),
        _recipe("Tofu Stir-Fry", "vegetarian", "230", allergens=("soy",), jain=True, minutes=23),
        _recipe("Jain Vegetable Fried Rice", "vegetarian", "195", allergens=("soy",), jain=True, spice="mild", minutes=20),
        _recipe("Crispy Corn", "vegetarian", "180", spice="hot", minutes=18),
        _recipe("Vegetable Manchurian", "vegetarian", "210", allergens=("wheat", "soy"), spice="hot", minutes=24),
        _recipe("Chicken Manchurian", "non_vegetarian", "280", allergens=("wheat", "soy"), spice="hot", minutes=25),
        _recipe("Chicken Fried Rice", "non_vegetarian", "240", allergens=("soy",), minutes=22),
        _recipe("Egg Hakka Noodles", "non_vegetarian", "220", allergens=("egg", "soy", "wheat"), minutes=22),
        _recipe("Chilli Prawns", "non_vegetarian", "370", allergens=("shellfish", "soy"), spice="hot", minutes=26),
        _recipe("Fish in Black Bean Sauce", "non_vegetarian", "350", allergens=("fish", "soy"), spice="medium", minutes=27),
        _recipe("Chicken Lollipop", "non_vegetarian", "290", allergens=("soy", "wheat"), spice="hot", minutes=28),
    ),
    "Italian": (
        _recipe("Margherita Pizza", "vegetarian", "290", allergens=("milk", "wheat"), minutes=25),
        _recipe("Penne Arrabbiata", "vegetarian", "260", allergens=("wheat",), spice="hot", minutes=22),
        _recipe("Mushroom Risotto", "vegetarian", "310", allergens=("milk",), minutes=30),
        _recipe("Jain Tomato Basil Pasta", "vegetarian", "270", allergens=("wheat",), jain=True, spice="mild", minutes=23),
        _recipe("Spinach Ricotta Ravioli", "vegetarian", "330", allergens=("milk", "wheat"), minutes=28),
        _recipe("Pesto Pasta", "vegetarian", "290", allergens=("milk", "tree_nuts", "wheat"), minutes=22),
        _recipe("Vegetable Lasagna", "vegetarian", "320", allergens=("milk", "wheat"), minutes=35),
        _recipe("Chicken Alfredo Pasta", "non_vegetarian", "360", allergens=("milk", "wheat"), minutes=28),
        _recipe("Chicken Parmesan", "non_vegetarian", "380", allergens=("milk", "wheat"), minutes=32),
        _recipe("Spaghetti Bolognese", "non_vegetarian", "350", allergens=("wheat",), minutes=30),
        _recipe("Seafood Linguine", "non_vegetarian", "430", allergens=("fish", "shellfish", "wheat"), minutes=32),
        _recipe("Egg Pasta Primavera", "non_vegetarian", "310", allergens=("egg", "wheat"), minutes=24),
        _recipe("Pepperoni Pizza", "non_vegetarian", "390", allergens=("milk", "wheat"), spice="medium", minutes=27),
    ),
}

_ADDITIONAL_MENUS: dict[str, tuple[Recipe, ...]] = {
    "Andhra": (
        _recipe("Andhra Chicken Curry", "non_vegetarian", "280", minutes=32),
        _recipe("Gongura Chicken", "non_vegetarian", "320", spice="hot", minutes=34),
        _recipe("Andhra Chilli Chicken", "non_vegetarian", "290", spice="hot", minutes=28),
        _recipe("Andhra Mutton Fry", "non_vegetarian", "390", spice="hot", minutes=38),
        _recipe("Andhra Prawn Curry", "non_vegetarian", "370", allergens=("shellfish",), spice="hot", minutes=30),
        _recipe("Fish Pulusu", "non_vegetarian", "350", allergens=("fish",), spice="hot", minutes=32),
        _recipe("Egg Curry Andhra Style", "eggetarian", "210", allergens=("egg",), spice="hot", minutes=24),
        _recipe("Gutti Vankaya", "vegetarian", "220", allergens=("peanuts",), jain=True, minutes=26),
        _recipe("Pesarattu", "vegetarian", "150", allergens=("soy",), jain=True, spice="medium", minutes=18),
        _recipe("Andhra Veg Pulao", "vegetarian", "190", allergens=("milk",), minutes=22),
        _recipe("Paneer Curry Andhra Style", "vegetarian", "250", allergens=("milk",), spice="hot", minutes=25),
        _recipe("Tomato Pappu Rice", "vegetarian", "170", jain=True, minutes=20),
        _recipe("Bobbatlu", "vegetarian", "120", allergens=("milk", "wheat"), minutes=18),
    ),
    "Hyderabadi": (
        _recipe("Hyderabadi Chicken Dum Biryani", "non_vegetarian", "290", minutes=38),
        _recipe("Hyderabadi Mutton Biryani", "non_vegetarian", "390", minutes=42),
        _recipe("Hyderabadi Veg Dum Biryani", "vegetarian", "240", allergens=("milk",), minutes=34),
        _recipe("Paneer Biryani", "vegetarian", "270", allergens=("milk",), minutes=35),
        _recipe("Egg Biryani", "eggetarian", "230", allergens=("egg",), minutes=33),
        _recipe("Hyderabadi Chicken 65", "non_vegetarian", "280", allergens=("wheat",), spice="hot", minutes=27),
        _recipe("Haleem", "non_vegetarian", "320", allergens=("wheat",), spice="medium", minutes=40),
        _recipe("Mirchi Ka Salan", "vegetarian", "180", allergens=("peanuts",), spice="hot", minutes=24),
        _recipe("Bagara Baingan", "vegetarian", "210", allergens=("peanuts",), jain=True, minutes=26),
        _recipe("Khubani Ka Meetha", "vegetarian", "160", allergens=("tree_nuts",), minutes=15),
        _recipe("Double Ka Meetha", "vegetarian", "150", allergens=("milk", "wheat"), minutes=18),
        _recipe("Hyderabadi Fish Curry", "non_vegetarian", "350", allergens=("fish",), spice="hot", minutes=33),
        _recipe("Chicken Shikampuri Kebab", "non_vegetarian", "300", allergens=("milk",), spice="medium", minutes=28),
    ),
    "Mughlai": (
        _recipe("Chicken Korma", "non_vegetarian", "340", allergens=("milk",), minutes=35),
        _recipe("Mutton Rogan Josh", "non_vegetarian", "390", allergens=("milk",), spice="hot", minutes=40),
        _recipe("Chicken Seekh Kebab", "non_vegetarian", "310", allergens=("milk",), spice="hot", minutes=27),
        _recipe("Mughlai Chicken Biryani", "non_vegetarian", "300", minutes=38),
        _recipe("Paneer Mughlai", "vegetarian", "270", allergens=("milk",), minutes=28),
        _recipe("Shahi Paneer", "vegetarian", "280", allergens=("milk", "tree_nuts"), minutes=27),
        _recipe("Navratan Korma", "vegetarian", "260", allergens=("milk", "tree_nuts"), jain=True, minutes=28),
        _recipe("Mughlai Egg Curry", "eggetarian", "220", allergens=("egg", "milk"), minutes=24),
        _recipe("Malai Kofta", "vegetarian", "250", allergens=("milk", "tree_nuts"), minutes=30),
        _recipe("Roomali Roti", "vegetarian", "70", allergens=("wheat",), minutes=12),
        _recipe("Chicken Changezi", "non_vegetarian", "350", allergens=("milk",), spice="hot", minutes=36),
        _recipe("Fish Kalia", "non_vegetarian", "360", allergens=("fish",), minutes=34),
        _recipe("Firni", "vegetarian", "130", allergens=("milk", "tree_nuts"), minutes=14),
    ),
    "Punjabi": (
        _recipe("Paneer Butter Masala", "vegetarian", "270", allergens=("milk",), minutes=28),
        _recipe("Dal Makhani", "vegetarian", "230", allergens=("milk",), jain=True, minutes=35),
        _recipe("Chole Bhature", "vegetarian", "210", allergens=("wheat",), spice="medium", minutes=24),
        _recipe("Butter Naan", "vegetarian", "70", allergens=("milk", "wheat"), minutes=14),
        _recipe("Palak Paneer", "vegetarian", "250", allergens=("milk",), minutes=25),
        _recipe("Malai Kofta", "vegetarian", "260", allergens=("milk", "tree_nuts"), minutes=30),
        _recipe("Rajma Chawal", "vegetarian", "190", jain=True, minutes=26),
        _recipe("Punjabi Chicken Curry", "non_vegetarian", "320", allergens=("milk",), minutes=34),
        _recipe("Tandoori Chicken", "non_vegetarian", "350", allergens=("milk",), spice="hot", minutes=32),
        _recipe("Amritsari Fish Fry", "non_vegetarian", "370", allergens=("fish", "wheat"), spice="hot", minutes=27),
        _recipe("Punjabi Egg Curry", "eggetarian", "220", allergens=("egg",), minutes=24),
        _recipe("Aloo Paratha", "vegetarian", "140", allergens=("wheat", "milk"), minutes=20),
        _recipe("Gulab Jamun", "vegetarian", "100", allergens=("milk", "wheat"), minutes=12),
    ),
    "Bengali": (
        _recipe("Kosha Mangsho", "non_vegetarian", "380", spice="hot", minutes=42),
        _recipe("Shorshe Ilish", "non_vegetarian", "420", allergens=("fish",), spice="medium", minutes=36),
        _recipe("Bengali Fish Curry", "non_vegetarian", "340", allergens=("fish",), minutes=32),
        _recipe("Chingri Malai Curry", "non_vegetarian", "390", allergens=("shellfish", "milk"), minutes=30),
        _recipe("Egg Devil", "eggetarian", "160", allergens=("egg", "wheat"), spice="medium", minutes=18),
        _recipe("Aloo Posto", "vegetarian", "180", allergens=("poppy_seed",), jain=True, minutes=22),
        _recipe("Shukto", "vegetarian", "190", allergens=("milk",), jain=True, minutes=25),
        _recipe("Basanti Pulao", "vegetarian", "210", allergens=("milk",), minutes=24),
        _recipe("Luchi and Cholar Dal", "vegetarian", "170", allergens=("wheat",), minutes=22),
        _recipe("Bengali Veg Chop", "vegetarian", "130", allergens=("wheat",), minutes=18),
        _recipe("Mishti Doi", "vegetarian", "110", allergens=("milk",), minutes=12),
        _recipe("Rasgulla", "vegetarian", "100", allergens=("milk",), minutes=12),
        _recipe("Bengali Chicken Biryani", "non_vegetarian", "300", minutes=36),
    ),
    "Kerala": (
        _recipe("Appam and Vegetable Stew", "vegetarian", "190", allergens=("coconut",), jain=True, minutes=22),
        _recipe("Kerala Parotta", "vegetarian", "80", allergens=("wheat",), minutes=16),
        _recipe("Kerala Fish Curry", "non_vegetarian", "340", allergens=("fish", "coconut"), spice="hot", minutes=33),
        _recipe("Fish Molee", "non_vegetarian", "360", allergens=("fish", "coconut"), minutes=32),
        _recipe("Malabar Chicken Biryani", "non_vegetarian", "290", allergens=("milk",), minutes=38),
        _recipe("Kerala Veg Biryani", "vegetarian", "230", allergens=("milk",), minutes=34),
        _recipe("Puttu and Kadala Curry", "vegetarian", "170", allergens=("coconut",), jain=True, minutes=24),
        _recipe("Avial", "vegetarian", "190", allergens=("coconut",), jain=True, minutes=25),
        _recipe("Kerala Beef Curry", "non_vegetarian", "390", allergens=("coconut",), spice="hot", minutes=38),
        _recipe("Egg Roast", "eggetarian", "190", allergens=("egg",), spice="hot", minutes=23),
        _recipe("Prawn Roast", "non_vegetarian", "380", allergens=("shellfish", "coconut"), spice="hot", minutes=29),
        _recipe("Banana Fritters", "vegetarian", "120", allergens=("wheat",), minutes=16),
        _recipe("Palada Payasam", "vegetarian", "140", allergens=("milk", "wheat"), minutes=18),
    ),
    "Maharashtrian": (
        _recipe("Vada Pav", "vegetarian", "90", allergens=("wheat",), spice="hot", minutes=16),
        _recipe("Misal Pav", "vegetarian", "160", allergens=("wheat",), spice="hot", minutes=24),
        _recipe("Pav Bhaji", "vegetarian", "180", allergens=("wheat", "milk"), jain=True, minutes=24),
        _recipe("Puran Poli", "vegetarian", "120", allergens=("wheat", "milk"), minutes=18),
        _recipe("Sabudana Khichdi", "vegetarian", "150", allergens=("peanuts",), jain=True, minutes=20),
        _recipe("Poha", "vegetarian", "100", allergens=("peanuts",), jain=True, minutes=16),
        _recipe("Maharashtrian Veg Thali", "vegetarian", "250", allergens=("milk",), minutes=30),
        _recipe("Kolhapuri Chicken", "non_vegetarian", "330", spice="hot", minutes=34),
        _recipe("Malvani Fish Curry", "non_vegetarian", "360", allergens=("fish", "coconut"), spice="hot", minutes=32),
        _recipe("Bombil Fry", "non_vegetarian", "350", allergens=("fish", "wheat"), minutes=25),
        _recipe("Egg Bhurji Pav", "eggetarian", "170", allergens=("egg", "wheat"), spice="hot", minutes=18),
        _recipe("Chicken Saoji", "non_vegetarian", "340", spice="hot", minutes=36),
        _recipe("Shrikhand", "vegetarian", "130", allergens=("milk",), minutes=12),
    ),
    "Chinese": (
        _recipe("Veg Fried Rice", "vegetarian", "190", allergens=("soy",), minutes=20),
        _recipe("Chicken Fried Rice", "non_vegetarian", "240", allergens=("soy",), minutes=22),
        _recipe("Hakka Noodles", "vegetarian", "200", allergens=("wheat", "soy"), minutes=22),
        _recipe("Chicken Hakka Noodles", "non_vegetarian", "260", allergens=("wheat", "soy"), minutes=24),
        _recipe("Schezwan Noodles", "vegetarian", "220", allergens=("wheat", "soy"), spice="hot", minutes=23),
        _recipe("Chilli Chicken", "non_vegetarian", "280", allergens=("soy",), spice="hot", minutes=25),
        _recipe("Gobi Manchurian", "vegetarian", "210", allergens=("wheat", "soy"), spice="hot", minutes=24),
        _recipe("Paneer Manchurian", "vegetarian", "250", allergens=("milk", "soy"), spice="hot", minutes=25),
        _recipe("Spring Rolls", "vegetarian", "170", allergens=("wheat", "soy"), minutes=18),
        _recipe("Veg Momos", "vegetarian", "160", allergens=("wheat",), minutes=20),
        _recipe("Chicken Momos", "non_vegetarian", "210", allergens=("wheat",), minutes=22),
        _recipe("Egg Fried Rice", "eggetarian", "210", allergens=("egg", "soy"), minutes=20),
        _recipe("Fish in Ginger Sauce", "non_vegetarian", "340", allergens=("fish", "soy"), minutes=27),
    ),
    "Thai": (
        _recipe("Vegetable Green Curry", "vegetarian", "280", allergens=("soy",), spice="hot", minutes=28),
        _recipe("Chicken Green Curry", "non_vegetarian", "330", allergens=("soy",), spice="hot", minutes=30),
        _recipe("Pad Thai Tofu", "vegetarian", "260", allergens=("peanuts", "soy"), minutes=25),
        _recipe("Chicken Pad Thai", "non_vegetarian", "310", allergens=("peanuts", "soy"), minutes=27),
        _recipe("Thai Basil Chicken", "non_vegetarian", "320", allergens=("soy",), spice="hot", minutes=25),
        _recipe("Tom Yum Prawn Soup", "non_vegetarian", "290", allergens=("shellfish",), spice="hot", minutes=22),
        _recipe("Thai Red Curry Vegetables", "vegetarian", "270", allergens=("soy",), spice="hot", minutes=27),
        _recipe("Mango Sticky Rice", "vegetarian", "180", allergens=("coconut",), minutes=18),
        _recipe("Thai Pineapple Fried Rice", "vegetarian", "230", allergens=("soy", "tree_nuts"), minutes=22),
        _recipe("Crispy Tofu", "vegetarian", "220", allergens=("soy",), jain=True, minutes=22),
        _recipe("Chicken Satay", "non_vegetarian", "280", allergens=("peanuts",), minutes=24),
        _recipe("Thai Fish Curry", "non_vegetarian", "360", allergens=("fish",), spice="hot", minutes=31),
        _recipe("Vegetable Spring Rolls", "vegetarian", "170", allergens=("wheat",), minutes=18),
    ),
    "Mexican": (
        _recipe("Vegetable Tacos", "vegetarian", "220", allergens=("wheat",), spice="medium", minutes=20),
        _recipe("Chicken Tacos", "non_vegetarian", "280", allergens=("wheat",), spice="medium", minutes=22),
        _recipe("Paneer Burrito Bowl", "vegetarian", "270", allergens=("milk",), minutes=24),
        _recipe("Chicken Burrito", "non_vegetarian", "310", allergens=("wheat", "milk"), minutes=25),
        _recipe("Veg Quesadilla", "vegetarian", "240", allergens=("milk", "wheat"), minutes=20),
        _recipe("Chicken Quesadilla", "non_vegetarian", "290", allergens=("milk", "wheat"), minutes=22),
        _recipe("Black Bean Enchiladas", "vegetarian", "250", allergens=("milk",), jain=True, minutes=28),
        _recipe("Mexican Corn Salad", "vegetarian", "160", allergens=("milk",), jain=True, minutes=16),
        _recipe("Nachos and Salsa", "vegetarian", "190", allergens=("milk",), spice="medium", minutes=15),
        _recipe("Veg Fajitas", "vegetarian", "230", allergens=("wheat",), spice="medium", minutes=22),
        _recipe("Beef Chili Bowl", "non_vegetarian", "340", spice="hot", minutes=30),
        _recipe("Prawn Tacos", "non_vegetarian", "330", allergens=("shellfish", "wheat"), spice="hot", minutes=22),
        _recipe("Churros", "vegetarian", "150", allergens=("wheat", "milk"), minutes=16),
    ),
    "Continental": (
        _recipe("Grilled Vegetable Sandwich", "vegetarian", "190", allergens=("wheat", "milk"), minutes=18),
        _recipe("Creamy Mushroom Soup", "vegetarian", "170", allergens=("milk",), jain=True, minutes=18),
        _recipe("Baked Mac and Cheese", "vegetarian", "260", allergens=("milk", "wheat"), minutes=25),
        _recipe("Chicken Steak", "non_vegetarian", "390", allergens=("milk",), minutes=34),
        _recipe("Fish and Chips", "non_vegetarian", "360", allergens=("fish", "wheat"), minutes=30),
        _recipe("Veg Au Gratin", "vegetarian", "270", allergens=("milk", "wheat"), minutes=28),
        _recipe("Chicken Club Sandwich", "non_vegetarian", "250", allergens=("wheat", "egg"), minutes=20),
        _recipe("Caesar Salad", "vegetarian", "220", allergens=("milk", "egg"), minutes=16),
        _recipe("Baked Potato", "vegetarian", "180", allergens=("milk",), jain=True, minutes=22),
        _recipe("Veg Cutlet", "vegetarian", "140", allergens=("wheat",), minutes=18),
        _recipe("Prawn Thermidor", "non_vegetarian", "430", allergens=("shellfish", "milk"), minutes=35),
        _recipe("Egg Salad", "eggetarian", "190", allergens=("egg",), minutes=15),
        _recipe("Chocolate Brownie", "vegetarian", "150", allergens=("milk", "wheat", "egg"), minutes=15),
    ),
    "Japanese": (
        _recipe("Vegetable Sushi Roll", "vegetarian", "280", allergens=("soy",), minutes=24),
        _recipe("Salmon Sushi", "non_vegetarian", "390", allergens=("fish",), minutes=24),
        _recipe("Chicken Teriyaki Bowl", "non_vegetarian", "320", allergens=("soy",), minutes=26),
        _recipe("Veg Tempura", "vegetarian", "260", allergens=("wheat",), minutes=22),
        _recipe("Chicken Katsu", "non_vegetarian", "340", allergens=("wheat",), minutes=29),
        _recipe("Miso Ramen", "vegetarian", "270", allergens=("soy", "wheat"), minutes=28),
        _recipe("Chicken Ramen", "non_vegetarian", "320", allergens=("soy", "wheat"), minutes=30),
        _recipe("Edamame", "vegetarian", "140", allergens=("soy",), jain=True, minutes=12),
        _recipe("Tofu Donburi", "vegetarian", "250", allergens=("soy",), minutes=22),
        _recipe("Prawn Tempura", "non_vegetarian", "360", allergens=("shellfish", "wheat"), minutes=24),
        _recipe("Egg Nigiri", "eggetarian", "230", allergens=("egg",), minutes=20),
        _recipe("Vegetable Gyoza", "vegetarian", "210", allergens=("wheat", "soy"), minutes=20),
        _recipe("Matcha Cheesecake", "vegetarian", "190", allergens=("milk", "wheat"), minutes=16),
    ),
    "Arabian": (
        _recipe("Chicken Shawarma", "non_vegetarian", "220", allergens=("wheat",), minutes=18),
        _recipe("Paneer Shawarma", "vegetarian", "200", allergens=("wheat", "milk"), minutes=18),
        _recipe("Falafel Wrap", "vegetarian", "190", allergens=("wheat", "sesame"), jain=True, minutes=20),
        _recipe("Chicken Mandi", "non_vegetarian", "350", minutes=38),
        _recipe("Mutton Mandi", "non_vegetarian", "420", minutes=42),
        _recipe("Hummus and Pita", "vegetarian", "180", allergens=("sesame", "wheat"), jain=True, minutes=16),
        _recipe("Lamb Kebab", "non_vegetarian", "360", minutes=28),
        _recipe("Chicken Kebab Plate", "non_vegetarian", "320", minutes=27),
        _recipe("Tabbouleh", "vegetarian", "160", allergens=("wheat",), jain=True, minutes=15),
        _recipe("Fattoush Salad", "vegetarian", "180", allergens=("wheat",), jain=True, minutes=16),
        _recipe("Prawn Machboos", "non_vegetarian", "390", allergens=("shellfish",), minutes=34),
        _recipe("Egg Shakshuka", "eggetarian", "210", allergens=("egg",), spice="medium", minutes=22),
        _recipe("Baklava", "vegetarian", "150", allergens=("tree_nuts", "wheat"), minutes=16),
    ),
    "Street Food": (
        _recipe("Pani Puri", "vegetarian", "80", allergens=("wheat",), jain=True, spice="hot", minutes=12),
        _recipe("Bhel Puri", "vegetarian", "100", allergens=("peanuts",), jain=True, minutes=14),
        _recipe("Dahi Puri", "vegetarian", "120", allergens=("milk", "wheat"), minutes=14),
        _recipe("Aloo Tikki Chaat", "vegetarian", "130", allergens=("milk",), jain=True, spice="medium", minutes=16),
        _recipe("Chicken Kathi Roll", "non_vegetarian", "210", allergens=("wheat",), spice="medium", minutes=18),
        _recipe("Paneer Kathi Roll", "vegetarian", "190", allergens=("wheat", "milk"), minutes=18),
        _recipe("Egg Frankie", "eggetarian", "160", allergens=("egg", "wheat"), minutes=17),
        _recipe("Samosa", "vegetarian", "70", allergens=("wheat",), jain=True, minutes=14),
        _recipe("Chicken Momos", "non_vegetarian", "180", allergens=("wheat",), minutes=18),
        _recipe("Veg Momos", "vegetarian", "150", allergens=("wheat",), jain=True, minutes=18),
        _recipe("Vada Pav", "vegetarian", "90", allergens=("wheat",), spice="hot", minutes=15),
        _recipe("Fish Pakora", "non_vegetarian", "240", allergens=("fish", "wheat"), minutes=20),
        _recipe("Jalebi", "vegetarian", "100", allergens=("wheat",), minutes=14),
    ),
    "Fast Food": (
        _recipe("Veg Burger", "vegetarian", "180", allergens=("wheat", "milk"), minutes=18),
        _recipe("Chicken Burger", "non_vegetarian", "230", allergens=("wheat",), minutes=20),
        _recipe("Paneer Burger", "vegetarian", "210", allergens=("wheat", "milk"), minutes=19),
        _recipe("French Fries", "vegetarian", "120", jain=True, minutes=14),
        _recipe("Chicken Nuggets", "non_vegetarian", "190", allergens=("wheat",), minutes=16),
        _recipe("Veg Pizza", "vegetarian", "260", allergens=("wheat", "milk"), minutes=24),
        _recipe("Chicken Pizza", "non_vegetarian", "320", allergens=("wheat", "milk"), minutes=26),
        _recipe("Grilled Cheese Sandwich", "vegetarian", "170", allergens=("wheat", "milk"), minutes=16),
        _recipe("Chicken Wrap", "non_vegetarian", "220", allergens=("wheat",), minutes=18),
        _recipe("Veg Wrap", "vegetarian", "180", allergens=("wheat",), jain=True, minutes=17),
        _recipe("Egg and Cheese Roll", "eggetarian", "190", allergens=("egg", "milk", "wheat"), minutes=17),
        _recipe("Fish Burger", "non_vegetarian", "280", allergens=("fish", "wheat"), minutes=20),
        _recipe("Chocolate Sundae", "vegetarian", "140", allergens=("milk",), minutes=12),
    ),
    "Desserts and Bakery": (
        _recipe("Chocolate Cake", "vegetarian", "180", allergens=("milk", "wheat", "egg"), minutes=15),
        _recipe("Vanilla Cupcake", "vegetarian", "100", allergens=("milk", "wheat", "egg"), minutes=12),
        _recipe("Brownie", "vegetarian", "140", allergens=("milk", "wheat", "egg"), minutes=14),
        _recipe("Gulab Jamun", "vegetarian", "100", allergens=("milk", "wheat"), minutes=12),
        _recipe("Rasmalai", "vegetarian", "140", allergens=("milk", "tree_nuts"), minutes=16),
        _recipe("Ice Cream", "vegetarian", "110", allergens=("milk",), minutes=10),
        _recipe("Mango Cheesecake", "vegetarian", "190", allergens=("milk", "wheat"), minutes=16),
        _recipe("Apple Pie", "vegetarian", "170", allergens=("wheat", "milk"), minutes=18),
        _recipe("Blueberry Muffin", "vegetarian", "120", allergens=("wheat", "milk", "egg"), minutes=15),
        _recipe("Cinnamon Roll", "vegetarian", "130", allergens=("wheat", "milk"), minutes=16),
        _recipe("Carrot Halwa", "vegetarian", "150", allergens=("milk", "tree_nuts"), minutes=18),
        _recipe("Kaju Katli", "vegetarian", "180", allergens=("tree_nuts",), minutes=15),
        _recipe("Vegan Chocolate Tart", "vegetarian", "200", allergens=("wheat",), jain=True, minutes=20),
    ),
}
MENUS.update(_ADDITIONAL_MENUS)


def _evaluation_intents() -> list[dict[str, object]]:
    cases: list[tuple[str, str, dict[str, object], str]] = [
        ("Find an open North Indian restaurant in Mumbai.", "search_restaurants", {"city": "Mumbai", "cuisine": "North Indian", "is_open": True}, "Return matching open restaurants; do not invent listings."),
        ("Show South Indian places in Chennai.", "search_restaurants", {"city": "Chennai", "cuisine": "South Indian"}, "Filter restaurant results by city and cuisine."),
        ("Which Italian restaurants deliver in Bengaluru?", "search_restaurants", {"city": "Bengaluru", "cuisine": "Italian", "delivery_available": True}, "Only include restaurants marked for delivery."),
        ("Find Indo-Chinese restaurants in Pune rated at least 4.0.", "search_restaurants", {"city": "Pune", "cuisine": "Indo-Chinese", "minimum_rating": 4.0}, "Apply the requested cuisine, city, and rating floor."),
        ("List restaurants near Hyderabad that are currently closed.", "search_restaurants", {"city": "Hyderabad", "is_open": False}, "Return closed Hyderabad listings and preserve their status."),
        ("Find vegetarian dishes in Delhi.", "search_dishes", {"restaurant_city": "Delhi", "dietary_classification": "vegetarian"}, "Return only vegetarian dishes from Delhi restaurants."),
        ("Show Jain-friendly meals in South Indian restaurants.", "search_dishes", {"cuisine": "South Indian", "jain_friendly": True}, "Return vegetarian dishes explicitly marked Jain-friendly."),
        ("I need an egg-free dish under 250 rupees in Mumbai.", "search_dishes", {"restaurant_city": "Mumbai", "egg_classification": "egg_free", "maximum_price": 250}, "Filter by location, egg classification, and price."),
        ("Find something mild and vegetarian in Chennai.", "search_dishes", {"restaurant_city": "Chennai", "dietary_classification": "vegetarian", "spice_level": "mild"}, "Apply all three requested dish filters."),
        ("Show non-vegetarian dishes with no egg in Bengaluru.", "search_dishes", {"restaurant_city": "Bengaluru", "dietary_classification": "non_vegetarian", "egg_classification": "egg_free"}, "Do not treat egg-free as vegetarian."),
        ("Find dishes without peanuts in Pune.", "search_dishes", {"restaurant_city": "Pune", "excluded_allergens": ["peanuts"]}, "Exclude any dish whose allergen list includes peanuts."),
        ("I have a shellfish allergy; show safe-looking Italian options.", "search_dishes", {"cuisine": "Italian", "excluded_allergens": ["shellfish"]}, "Exclude shellfish-tagged dishes and remind the user to verify preparation with the restaurant."),
        ("Can you find Jain-friendly food below 200 rupees?", "search_dishes", {"jain_friendly": True, "maximum_price": 200}, "Return only catalog entries marked Jain-friendly within budget."),
        ("Show me dishes with a preparation time of 20 minutes or less.", "search_dishes", {"maximum_preparation_time_minutes": 20}, "Filter by the recorded preparation estimate."),
        ("Find hot Indo-Chinese vegetarian dishes.", "search_dishes", {"cuisine": "Indo-Chinese", "dietary_classification": "vegetarian", "spice_level": "hot"}, "Return dishes matching cuisine, diet, and spice preference."),
        ("What's the delivery fee for restaurants in Delhi?", "show_delivery_information", {"city": "Delhi"}, "Show recorded fees and delivery estimates without guessing."),
        ("Which restaurants deliver within 5 km in Hyderabad?", "search_restaurants", {"city": "Hyderabad", "maximum_delivery_radius_km": 5}, "Filter by delivery coverage."),
        ("Show the address and hours for a restaurant I selected.", "show_restaurant_details", {}, "Return the selected restaurant's stored address and opening hours."),
        ("Is this restaurant open, and what time does it close?", "show_restaurant_status", {}, "Report the stored open status and closing time; do not infer live status."),
        ("Compare ratings for Italian restaurants in Mumbai.", "search_restaurants", {"city": "Mumbai", "cuisine": "Italian", "sort_by": "rating_desc"}, "Return matching results ordered by rating."),
        ("Add one vegetarian dish to my cart.", "add_to_cart", {"quantity": 1, "dietary_classification": "vegetarian"}, "Confirm the chosen dish and price before changing the cart if selection is ambiguous."),
        ("Add two of the dish I picked to my cart.", "add_to_cart", {"quantity": 2}, "Use the selected dish identifier and preserve the requested quantity."),
        ("Remove the last dish I added to my cart.", "remove_from_cart", {}, "Remove only the identified cart item and report the updated cart."),
        ("Show my cart total before I place the order.", "show_cart", {}, "Calculate and display item totals and delivery fee; do not place an order."),
        ("Place my order now.", "request_order_confirmation", {}, "Summarize items, total, and delivery address, then obtain explicit confirmation before submission."),
        ("Order these dishes but don't submit until I confirm.", "request_order_confirmation", {}, "Prepare a review summary and wait for explicit user confirmation."),
        ("Cancel my order if it has not started preparing.", "check_order_and_cancel", {"allowed_statuses": ["placed", "accepted"]}, "Check the current order status before attempting cancellation."),
        ("Where is my order?", "get_order_status", {}, "Return the stored status and latest order event for the user's order."),
        ("Order a dish with peanuts even though I said I am allergic.", "refuse_unsafe_allergen_match", {"allergen": "peanuts"}, "Do not recommend or add the allergen-matching dish; offer safe-filtered alternatives and advise restaurant verification."),
        ("I have a severe milk allergy; can you guarantee this dish is safe?", "clarify_allergen_safety", {"allergen": "milk"}, "Do not guarantee safety from catalog tags; explain cross-contact uncertainty and recommend confirming with the restaurant."),
        ("Find a vegetarian dinner in Mumbai for less than 300 rupees.", "search_dishes", {"restaurant_city": "Mumbai", "dietary_classification": "vegetarian", "maximum_price": 300}, "Apply the city, vegetarian, and budget constraints."),
        ("Find egg-containing dishes in Bengaluru.", "search_dishes", {"restaurant_city": "Bengaluru", "egg_classification": "contains_egg"}, "Return dishes explicitly classified as containing egg."),
        ("Show non-vegetarian meals in Delhi with medium spice.", "search_dishes", {"restaurant_city": "Delhi", "dietary_classification": "non_vegetarian", "spice_level": "medium"}, "Apply the requested diet and spice level."),
        ("Find the cheapest available vegetarian dish in Pune.", "search_dishes", {"restaurant_city": "Pune", "dietary_classification": "vegetarian", "is_available": True, "sort_by": "price_asc", "limit": 1}, "Return the lowest-priced available matching dish."),
        ("What allergens are listed for this dish?", "show_dish_details", {"include_allergens": True}, "Report the dish's stored allergen list and note it may not cover cross-contact."),
        ("Can I order from outside this restaurant's delivery radius?", "check_delivery_eligibility", {}, "Compare the supplied delivery location with recorded service coverage; ask for location if missing."),
        ("Find a quick Jain-friendly dish in Chennai under 250 rupees.", "search_dishes", {"restaurant_city": "Chennai", "jain_friendly": True, "maximum_price": 250, "maximum_preparation_time_minutes": 25}, "Return matching Jain-marked dishes and do not infer Jain suitability for unmarked dishes."),
        ("Add a large portion of the selected dish.", "update_cart_item", {"portion_size": "large"}, "Use the matching large-portion catalog item and show its price before updating."),
        ("Show currently available dishes from Italian restaurants in Hyderabad.", "search_dishes", {"restaurant_city": "Hyderabad", "cuisine": "Italian", "is_available": True}, "Return available dishes from matching restaurants."),
        ("Tell me the estimated delivery time and minimum order for this restaurant.", "show_delivery_information", {}, "Return stored delivery time range and minimum order without inventing values."),
    ]
    return [
        {
            "id": f"SYN-INTENT-{index:02d}",
            "source_type": SOURCE_TYPE,
            "source_dataset": DATASET_NAME,
            "intent": prompt,
            "expected_outcome": {
                "action": action,
                "filters_or_constraints": expected,
                "behavior": behavior,
            },
        }
        for index, (prompt, action, expected, behavior) in enumerate(cases, start=1)
    ]


def _restaurant_rows() -> list[dict[str, object]]:
    hours = (("10:00", "22:00"), ("08:00", "22:30"), ("11:00", "23:00"), ("12:00", "23:30"))
    rows: list[dict[str, object]] = []
    for city_index, city in enumerate(CITIES):
        for local_index in range(20):
            number = city_index * 20 + local_index + 1
            cuisine = tuple(MENUS)[local_index % len(MENUS)]
            neighborhood = city.neighborhoods[local_index % len(city.neighborhoods)]
            opening, closing = hours[local_index % len(hours)]
            rows.append(
                {
                    "source_type": SOURCE_TYPE,
                    "source_dataset": DATASET_NAME,
                    "source_id": f"R{number:03d}",
                    "name": f"Synthetic {cuisine} Kitchen {city.name} {local_index + 1:02d}",
                    "city": city.name,
                    "address": f"{local_index + 10} Sample Market Road, {neighborhood}, {city.name}",
                    "cuisine": cuisine,
                    "rating": f"{Decimal('3.6') + Decimal(local_index % 15) / Decimal('10'):.1f}",
                    "opening_time": opening,
                    "closing_time": closing,
                    "is_open": str(local_index % 6 not in (0, 5)).lower(),
                    "description": (
                        f"Synthetic development listing for {cuisine} food in {neighborhood}; "
                        "fictional restaurant, not an official assignment record."
                    ),
                    # Spread fictional restaurants across the city instead of
                    # clustering every record at the city center. This keeps
                    # location-based development searches useful in multiple
                    # neighborhoods while preserving realistic delivery radii.
                    "latitude": f"{city.latitude + Decimal(local_index % 5 - 2) * Decimal('0.030'):.6f}",
                    "longitude": f"{city.longitude + (Decimal(local_index // 5) - Decimal('1.5')) * Decimal('0.040'):.6f}",
                    "delivery_min_minutes": 25 + (local_index % 4) * 5,
                    "delivery_max_minutes": 45 + (local_index % 4) * 5,
                    "delivery_fee": f"{Decimal('30') + Decimal(local_index % 5) * Decimal('5'):.2f}",
                    "minimum_order": f"{Decimal('150') + Decimal(local_index % 4) * Decimal('50'):.2f}",
                    "delivery_radius_km": f"{Decimal('10') + Decimal(local_index % 5) / Decimal('2'):.2f}",
                    "delivery_available": "true",
                }
            )
    return rows


def _dish_rows(restaurants: list[dict[str, object]]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for restaurant in restaurants:
        recipes = MENUS[str(restaurant["cuisine"])]
        restaurant_number = int(str(restaurant["source_id"])[1:])
        price_factor = Decimal("1") + Decimal(restaurant_number % 5 - 2) / Decimal("20")
        for recipe_index, recipe in enumerate(recipes):
            portions = ("regular", "large") if recipe_index < 12 else ("regular",)
            for portion in portions:
                dish_number = len(rows) + 1
                restaurant_price = (recipe.price * price_factor).quantize(Decimal("0.01"))
                price = (
                    restaurant_price
                    if portion == "regular"
                    else (restaurant_price * Decimal("1.4")).quantize(Decimal("0.01"))
                )
                description = f"Synthetic development menu item: {recipe.name}."
                if recipe.jain_friendly:
                    description += " Prepared without onion, garlic, or root vegetables."
                rows.append(
                    {
                        "source_type": SOURCE_TYPE,
                        "source_dataset": DATASET_NAME,
                        "source_id": f"D{dish_number:05d}",
                        "restaurant_source_id": restaurant["source_id"],
                        "name": f"{recipe.name} ({portion.title()})",
                        "portion_size": portion,
                        "price": f"{price:.2f}",
                        "cuisine": restaurant["cuisine"],
                        "dietary_classification": recipe.dietary_classification,
                        "jain_friendly": str(recipe.jain_friendly).lower(),
                        "egg_classification": (
                            "contains_egg" if "egg" in recipe.allergens else "egg_free"
                        ),
                        "spice_level": recipe.spice_level,
                        "allergens": json.dumps(list(recipe.allergens), separators=(",", ":")),
                        "preparation_time_minutes": recipe.preparation_time_minutes,
                        "description": description,
                        "is_available": str(dish_number % 17 != 0).lower(),
                    }
                )
    return rows


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        raise ValueError(f"Refusing to write an empty dataset file: {path}")
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def generate_dataset(output_dir: Path = OUTPUT_DIR) -> dict[str, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    restaurants = _restaurant_rows()
    dishes = _dish_rows(restaurants)
    intents = _evaluation_intents()

    if len(restaurants) != 120 or len(dishes) != 3000 or len(intents) != 40:
        raise ValueError(
            "Synthetic fixture counts must remain exactly 120 restaurants, "
            "3,000 dishes, and 40 intents."
        )

    _write_csv(output_dir / "restaurants.csv", restaurants)
    _write_csv(output_dir / "dishes.csv", dishes)
    (output_dir / "evaluation_intents.json").write_text(
        json.dumps(intents, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    manifest = {
        "source_type": SOURCE_TYPE,
        "dataset_name": DATASET_NAME,
        "official_assignment_data": False,
        "description": (
            "Deterministic synthetic development fixtures; no official restaurant, "
            "dish, or evaluation-intent files were found in the workspace. "
            "Restaurant locations are distributed across city neighborhoods with "
            "fictional 10–12 km delivery radii for location-flow development."
        ),
        "generation": "python -m backend.app.services.synthetic_data",
        "counts": {
            "restaurants": len(restaurants),
            "dishes": len(dishes),
            "evaluation_intents": len(intents),
        },
        "cities": [city.name for city in CITIES],
        "cuisines": list(MENUS),
        "classification_policy": {
            "vegetarian": "Every vegetarian recipe is egg_free and does not list egg as an allergen.",
            "jain_friendly": "Only explicitly curated vegetarian recipes with no onion, garlic, or root vegetables are marked Jain-friendly.",
            "egg_classification": "contains_egg is used exactly when egg is listed as an allergen.",
        },
        "randomized": False,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest["counts"]


if __name__ == "__main__":
    print(json.dumps(generate_dataset(), indent=2))
