"""Stable food photography defaults used when a catalog row has no image URL."""

from urllib.parse import quote


_DISH_IMAGES = (
    ("paneer butter masala", "photo-1631452180519-c014fe946bc7"),
    ("butter paneer", "photo-1631452180519-c014fe946bc7"),
    ("fish curry", "photo-1626508035297-0cd27c397d1b"),
    ("chicken curry", "photo-1603894584373-5ac82b2ae398"),
    ("biryani", "photo-1563379091339-03246963d96c"),
    ("dosa", "photo-1668236543090-82eba5ee5976"),
    ("idli", "photo-1589301760014-d929f3979dbc"),
    ("fried rice", "photo-1603133872878-684f208fb84b"),
    ("burger", "photo-1568901346375-23c9450c58cd"),
    ("shawarma", "photo-1529006557810-274b9b2fc783"),
    ("momos", "photo-1563245372-f21724e3856d"),
    ("dumpling", "photo-1563245372-f21724e3856d"),
    ("pasta", "photo-1473093295043-cdd812d0e601"),
    ("ice cream", "photo-1501446529957-6226bd447c46"),
    ("gulab jamun", "photo-1666190092159-9a6f0f4f7d9f"),
    ("cake", "photo-1578985545062-69928b1d9587"),
    ("pizza", "photo-1579751626657-72bc17010498"),
    ("salad", "photo-1540189549336-e6e99c3679fe"),
    ("vegetable", "photo-1540189549336-e6e99c3679fe"),
    ("veg ", "photo-1540189549336-e6e99c3679fe"),
)


def food_image_url(name: str, *, category: str = "dish") -> str:
    normalized = name.casefold()
    photo_id = next((photo for keyword, photo in _DISH_IMAGES if keyword in normalized), None)
    if photo_id is None:
        photo_id = "photo-1547592180-85f173990554" if category == "dish" else "photo-1517248135467-4c7edcad34c4"
    return f"https://images.unsplash.com/{quote(photo_id)}?auto=format&fit=crop&w=900&q=82"
