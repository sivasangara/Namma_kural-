"""Reference data for the Sholinganallur pilot.

Two things are seeded from here:

1. `LOCALITIES` — approximate locality centroids for the Sholinganallur taluk
   dataset. These are geographic approximations used only to label a report's
   locality offline and to populate the manual-location picker. They are NOT
   official survey coordinates and are editable from the admin screen.
   Ward numbers are deliberately left empty — current official GCC ward/zone
   data must be entered via the admin screen, not hardcoded.

2. `DEFAULT_DEPARTMENTS` — a configurable category -> "Suggested Authority"
   routing table. Names use generic wording on purpose: the prototype does NOT
   assert real departmental responsibilities and does NOT claim a complaint was
   delivered to a government department.
"""
from __future__ import annotations

DISTRICT = "Chennai"
TALUK = "Sholinganallur"
ZONE = "Zone XV - Sholinganallur"

# (locality, latitude, longitude) — approximate centroids.
LOCALITIES: list[tuple[str, float, float]] = [
    ("Sholinganallur-I", 12.9010, 80.2210),
    ("Sholinganallur-II", 12.9060, 80.2260),
    ("Kottivakkam", 12.9400, 80.2600),
    ("Palavakkam", 12.9530, 80.2590),
    ("Neelangarai", 12.9250, 80.2560),
    ("Injambakkam", 12.9130, 80.2430),
    ("Semmancheri", 12.8760, 80.2360),
    ("Uthandi", 12.8990, 80.2450),
    ("Ullagaram", 12.9470, 80.1850),
    ("Perungudi", 12.9530, 80.2280),
    ("Pallikaranai", 12.9250, 80.1960),
    ("Karapakkam", 12.9160, 80.2200),
    ("Okkiyam Thoraipakkam", 12.9330, 80.2200),
    ("Madipakkam-I", 12.9620, 80.1980),
    ("Madipakkam-II", 12.9660, 80.2020),
    ("S. Kolathur", 12.9300, 80.1700),
    ("Jaladampet", 12.9760, 80.2160),
    ("Seevaram", 12.9680, 80.2100),
]

# Center of the pilot area, used as the default map view / manual-pick start.
PILOT_CENTER = (12.9160, 80.2210)
PILOT_DEFAULT_ZOOM = 14

# category -> (department display name, description)
DEFAULT_DEPARTMENTS: dict[str, tuple[str, str]] = {
    "Road": (
        "Roads / appropriate local authority",
        "Road surface issues such as potholes and damaged roads (Suggested Authority - Demo Routing).",
    ),
    "Garbage": (
        "Solid Waste Management / sanitation authority",
        "Garbage, waste accumulation and overflowing bins (Suggested Authority - Demo Routing).",
    ),
    "Water": (
        "Water / utility authority",
        "Water leakage and supply-related issues (Suggested Authority - Demo Routing).",
    ),
    "Drainage": (
        "Storm Water Drain / appropriate local authority",
        "Open or blocked drains and storm water issues (Suggested Authority - Demo Routing).",
    ),
    "Street Light": (
        "Electrical / appropriate local authority",
        "Damaged or non-functional street lights (Suggested Authority - Demo Routing).",
    ),
    "Tree": (
        "Parks / horticulture / relevant authority",
        "Fallen or hazardous trees (Suggested Authority - Demo Routing).",
    ),
    "Public Safety": (
        "Appropriate local authority",
        "General public-safety hazards (Suggested Authority - Demo Routing).",
    ),
    "Other": (
        "Appropriate local authority",
        "Uncategorised civic issues (Suggested Authority - Demo Routing).",
    ),
}

# AI-detected issue -> category mapping used by the analyzer / form.
ISSUE_TO_CATEGORY: dict[str, str] = {
    "Pothole": "Road",
    "Road Crack": "Road",
    "Damaged Road": "Road",
    "Waterlogging": "Drainage",
    "Garbage / Waste": "Garbage",
    "Overflowing Garbage Bin": "Garbage",
    "Water Leakage": "Water",
    "Open Drain": "Drainage",
    "Blocked Drain": "Drainage",
    "Damaged Street Light": "Street Light",
    "Fallen Tree": "Tree",
    "Other": "Other",
}

# Base severity per detected issue (see ai_service for the full rule set).
ISSUE_BASE_SEVERITY: dict[str, str] = {
    "Pothole": "High",
    "Road Crack": "Medium",
    "Damaged Road": "High",
    "Waterlogging": "High",
    "Fallen Tree": "High",
    "Blocked Drain": "High",
    "Water Leakage": "Medium",
    "Open Drain": "Medium",
    "Garbage / Waste": "Medium",
    "Overflowing Garbage Bin": "Medium",
    "Damaged Street Light": "Medium",
    "Other": "Low",
}
