"""Static geographic configuration for Chennai District (Greater Chennai Corporation).

Defines the 14 major named corridors and 24 selectable origins/destinations
with bilingual English and Tamil labels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


CHENNAI_PLACE_QUERY = "Chennai, Tamil Nadu, India"
CHENNAI_CENTER: Tuple[float, float] = (13.0475, 80.2375)
CHENNAI_DISTRICT_AREA_SQ_KM = 426.0


@dataclass(frozen=True)
class CorridorSpec:
    id: str
    name_en: str
    name_ta: str
    road_class: str
    free_flow_kmh: float
    osm_aliases: Tuple[str, ...]
    it_corridor: bool = False
    coastal_weekend: bool = False
    monsoon_sensitive: bool = False
    shopping_festival: bool = False
    # Reference polyline (lat, lon) inside Chennai District used to ensure every
    # canonical corridor is represented even if OSM tags vary.
    ref_coords: Tuple[Tuple[float, float], ...] = ()


CORRIDORS: Tuple[CorridorSpec, ...] = (
    CorridorSpec(
        id="anna_salai",
        name_en="Anna Salai (Mount Road)",
        name_ta="அண்ணா சாலை (மவுண்ட் ரோடு)",
        road_class="trunk",
        free_flow_kmh=46.0,
        osm_aliases=("anna salai", "mount road", "nh45", "nh 45", "annan salai"),
        shopping_festival=True,
        monsoon_sensitive=True,
        ref_coords=((13.0815, 80.2735), (13.0630, 80.2625), (13.0445, 80.2510), (13.0230, 80.2280), (13.0067, 80.2055)),
    ),
    CorridorSpec(
        id="gst_road",
        name_en="GST Road",
        name_ta="ஜி.எஸ்.டி சாலை",
        road_class="trunk",
        free_flow_kmh=54.0,
        osm_aliases=("grand southern trunk", "gst road", "gst", "nh32", "nh 32", "st. thomas mount"),
        monsoon_sensitive=True,
        ref_coords=((13.0067, 80.2055), (12.9941, 80.1750), (12.9780, 80.1610)),
    ),
    CorridorSpec(
        id="omr",
        name_en="Rajiv Gandhi Salai (OMR)",
        name_ta="ராஜீவ் காந்தி சாலை (OMR)",
        road_class="primary",
        free_flow_kmh=52.0,
        osm_aliases=("rajiv gandhi salai", "old mahabalipuram road", "omr", "it expressway", "sh49a"),
        it_corridor=True,
        monsoon_sensitive=True,
        ref_coords=((13.0035, 80.2520), (12.9780, 80.2495), (12.9520, 80.2420), (12.9180, 80.2310), (12.8950, 80.2275)),
    ),
    CorridorSpec(
        id="ecr",
        name_en="East Coast Road (ECR)",
        name_ta="கிழக்கு கடற்கரை சாலை (ECR)",
        road_class="primary",
        free_flow_kmh=52.0,
        osm_aliases=("east coast road", "ecr", "sh49", "sh 49"),
        coastal_weekend=True,
        ref_coords=((12.9890, 80.2610), (12.9630, 80.2585), (12.9310, 80.2520), (12.8960, 80.2470)),
    ),
    CorridorSpec(
        id="poonamallee_high_road",
        name_en="Poonamallee High Road",
        name_ta="பூந்தமல்லி நெடுஞ்சாலை",
        road_class="trunk",
        free_flow_kmh=46.0,
        osm_aliases=("poonamallee high road", "poondhamallee high road", "nh48", "nh 48"),
        monsoon_sensitive=True,
        ref_coords=((13.0810, 80.2700), (13.0790, 80.2450), (13.0760, 80.2150), (13.0725, 80.1850), (13.0680, 80.1600)),
    ),
    CorridorSpec(
        id="inner_ring_road",
        name_en="Inner Ring Road",
        name_ta="உள்வட்டச் சாலை",
        road_class="trunk",
        free_flow_kmh=50.0,
        osm_aliases=("inner ring road", "irr", "madhavaram"),
        monsoon_sensitive=False,
        ref_coords=((13.1280, 80.2140), (13.1050, 80.2060), (13.0820, 80.2005), (13.0400, 80.2055), (13.0080, 80.2065)),
    ),
    CorridorSpec(
        id="jawaharlal_nehru_road",
        name_en="Jawaharlal Nehru Road (100 Feet Road)",
        name_ta="ஜவஹர்லால் நேரு சாலை (100 அடி சாலை)",
        road_class="primary",
        free_flow_kmh=46.0,
        osm_aliases=("jawaharlal nehru", "100 feet road", "100 ft road", "jn road"),
        shopping_festival=True,
        monsoon_sensitive=True,
        ref_coords=((13.0930, 80.2060), (13.0710, 80.2050), (13.0500, 80.2105), (13.0280, 80.2085), (13.0080, 80.2065)),
    ),
    CorridorSpec(
        id="evr_periyar_salai",
        name_en="EVR Periyar Salai",
        name_ta="ஈ.வே.ரா. பெரியார் சாலை",
        road_class="primary",
        free_flow_kmh=44.0,
        osm_aliases=("evr periyar", "e.v.r. periyar", "periyar evr", "evr salai"),
        monsoon_sensitive=True,
        ref_coords=((13.0815, 80.2680), (13.0795, 80.2490), (13.0775, 80.2280), (13.0750, 80.2050)),
    ),
    CorridorSpec(
        id="kamarajar_salai",
        name_en="Kamarajar Salai (Beach Road)",
        name_ta="காமராஜர் சாலை (கடற்கரை சாலை)",
        road_class="primary",
        free_flow_kmh=45.0,
        osm_aliases=("kamarajar salai", "kamarajar promenade", "beach road", "marina"),
        coastal_weekend=True,
        ref_coords=((13.0740, 80.2875), (13.0580, 80.2835), (13.0420, 80.2795), (13.0300, 80.2785)),
    ),
    CorridorSpec(
        id="sardar_patel_road",
        name_en="Sardar Patel Road",
        name_ta="சர்தார் படேல் சாலை",
        road_class="primary",
        free_flow_kmh=45.0,
        osm_aliases=("sardar patel road", "sp road"),
        it_corridor=True,
        monsoon_sensitive=True,
        ref_coords=((13.0075, 80.2140), (13.0070, 80.2320), (13.0055, 80.2525)),
    ),
    CorridorSpec(
        id="velachery_main_road",
        name_en="Velachery Main Road",
        name_ta="வேளச்சேரி பிரதான சாலை",
        road_class="secondary",
        free_flow_kmh=38.0,
        osm_aliases=("velachery main road", "velachery road", "velachery high road"),
        monsoon_sensitive=True,
        ref_coords=((13.0065, 80.2210), (12.9920, 80.2200), (12.9780, 80.2205), (12.9620, 80.2140)),
    ),
    CorridorSpec(
        id="arcot_road",
        name_en="Arcot Road",
        name_ta="ஆற்காடு சாலை",
        road_class="secondary",
        free_flow_kmh=36.0,
        osm_aliases=("arcot road", "ns krishnan salai", "n.s.k. salai"),
        shopping_festival=True,
        monsoon_sensitive=True,
        ref_coords=((13.0525, 80.2250), (13.0500, 80.2080), (13.0460, 80.1850), (13.0390, 80.1610)),
    ),
    CorridorSpec(
        id="mount_poonamallee_road",
        name_en="Mount-Poonamallee Road",
        name_ta="மவுண்ட்-பூந்தமல்லி சாலை",
        road_class="primary",
        free_flow_kmh=44.0,
        osm_aliases=("mount poonamallee", "mount-poonamallee", "mount poonamalle"),
        monsoon_sensitive=True,
        ref_coords=((13.0070, 80.2020), (13.0210, 80.1820), (13.0360, 80.1600)),
    ),
    CorridorSpec(
        id="taylors_road",
        name_en="Taylors Road",
        name_ta="டெய்லர்ஸ் சாலை",
        road_class="tertiary",
        free_flow_kmh=34.0,
        osm_aliases=("taylors road", "taylor's road", "tailors road"),
        monsoon_sensitive=True,
        ref_coords=((13.0810, 80.2375), (13.0760, 80.2370), (13.0700, 80.2365)),
    ),
)

CORRIDOR_BY_ID: Dict[str, CorridorSpec] = {c.id: c for c in CORRIDORS}


@dataclass(frozen=True)
class PlaceSpec:
    id: str
    name_en: str
    name_ta: str
    lat: float
    lon: float
    zone: str


PLACES: Tuple[PlaceSpec, ...] = (
    PlaceSpec("tambaram", "Tambaram", "தாம்பரம்", 12.9249, 80.1000, "south_suburb"),
    PlaceSpec("chromepet", "Chromepet", "குரோம்பேட்டை", 12.9516, 80.1462, "south_suburb"),
    PlaceSpec("pallavaram", "Pallavaram", "பல்லாவரம்", 12.9675, 80.1491, "south_suburb"),
    PlaceSpec("airport", "Airport", "விமான நிலையம்", 12.9941, 80.1709, "south"),
    PlaceSpec("guindy", "Guindy", "கிண்டி", 13.0067, 80.2206, "south_central"),
    PlaceSpec("velachery", "Velachery", "வேளச்சேரி", 12.9815, 80.2180, "south"),
    PlaceSpec("adyar", "Adyar", "அடையாறு", 13.0012, 80.2565, "south_east"),
    PlaceSpec("t_nagar", "T. Nagar", "தி. நகர்", 13.0418, 80.2341, "central"),
    PlaceSpec("mylapore", "Mylapore", "மயிலாப்பூர்", 13.0368, 80.2676, "central_east"),
    PlaceSpec("anna_nagar", "Anna Nagar", "அண்ணா நகர்", 13.0850, 80.2101, "north_west"),
    PlaceSpec("koyambedu", "Koyambedu", "கோயம்பேடு", 13.0694, 80.1948, "west"),
    PlaceSpec("vadapalani", "Vadapalani", "வடபழனி", 13.0500, 80.2121, "west_central"),
    PlaceSpec("egmore", "Egmore", "எழும்பூர்", 13.0732, 80.2609, "central"),
    PlaceSpec("central_station", "Central Station", "சென்னை சென்ட்ரல்", 13.0827, 80.2750, "central_north"),
    PlaceSpec("marina_beach", "Marina Beach", "மெரினா கடற்கரை", 13.0500, 80.2824, "east"),
    PlaceSpec("royapuram", "Royapuram", "ராயபுரம்", 13.1143, 80.2932, "north"),
    PlaceSpec("ambattur", "Ambattur", "அம்பத்தூர்", 13.1143, 80.1548, "north_west"),
    PlaceSpec("perambur", "Perambur", "பெரம்பூர்", 13.1187, 80.2337, "north"),
    PlaceSpec("porur", "Porur", "போரூர்", 13.0382, 80.1565, "west"),
    PlaceSpec("sholinganallur", "Sholinganallur", "சோழிங்கநல்லூர்", 12.9010, 80.2279, "omr_south"),
    PlaceSpec("perungudi", "Perungudi", "பெருங்குடி", 12.9654, 80.2461, "omr_mid"),
    PlaceSpec("thiruvanmiyur", "Thiruvanmiyur", "திருவான்மியூர்", 12.9830, 80.2594, "south_east"),
    PlaceSpec("kodambakkam", "Kodambakkam", "கோடம்பாக்கம்", 13.0521, 80.2255, "central_west"),
    PlaceSpec("saidapet", "Saidapet", "சைதாப்பேட்டை", 13.0213, 80.2231, "central_south"),
)

PLACE_BY_ID: Dict[str, PlaceSpec] = {p.id: p for p in PLACES}

# Road class defaults (used for non-corridor edges in OSMnx routing graph)
ROAD_CLASS_FREE_FLOW: Dict[str, float] = {
    "motorway": 65.0,
    "trunk": 48.0,
    "primary": 42.0,
    "secondary": 36.0,
    "tertiary": 30.0,
    "residential": 24.0,
    "unclassified": 24.0,
}

# Congestion thresholds (km/h)
# light: >= 32 km/h, moderate: 18 <= speed < 32 km/h, heavy: < 18 km/h
CONGESTION_LIGHT_MIN_KMH = 32.0
CONGESTION_MODERATE_MIN_KMH = 18.0


def speed_to_congestion_class(speed_kmh: float) -> str:
    """Map speed in km/h to discrete congestion class."""
    if speed_kmh >= CONGESTION_LIGHT_MIN_KMH:
        return "light"
    if speed_kmh >= CONGESTION_MODERATE_MIN_KMH:
        return "moderate"
    return "heavy"
