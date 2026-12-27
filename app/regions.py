"""Regions served by the cluster, and a synthetic customer directory."""
import random
import zlib
from datetime import date, timedelta

DISTRICT = "Meerut"
# x, y place the node on the network view (schematic, not a map)
REGIONS = {
    "siwalkhas": ("Siwalkhas", .09, .30), "sardhana": ("Sardhana", .24, .76), "hastinapur": ("Hastinapur", .37, .22),
    "kithore": ("Kithore", .91, .34), "cantt": ("Meerut Cantt", .63, .20), "meerut": ("Meerut City", .76, .78),
    "south": ("Meerut South", .50, .84),
}
PORTS = {r: 8101 + i for i, r in enumerate(REGIONS)}
FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Sana", "Vikram", "Isha", "Arjun", "Neha", "Imran", "Pooja",
         "Harpreet", "Lakshmi", "Manoj", "Farah", "Nitin", "Ritu", "Sandeep", "Kavita", "Aslam", "Sunita"]
LAST = ["Sharma", "Verma", "Tyagi", "Chaudhary", "Khan", "Saini", "Gupta", "Jain", "Malik", "Rana", "Siddiqui", "Pal"]


INDIA = ["Delhi", "Mumbai", "Lucknow", "Jaipur", "Bengaluru", "Kolkata", "Noida", "Ghaziabad", "Chandigarh", "Pune"]
ABROAD = ["Dubai, UAE", "Singapore", "London, UK", "Toronto, Canada", "Kathmandu, Nepal", "Hong Kong"]


def is_outside(account):
    """Accounts outside Meerut. In the demo their IDs start with IN (India) or GL (abroad)."""
    return account[:2] in ("IN", "GL") and account[2:].isdigit()


def place_of(account):
    if account == "ATM":
        return "ATM"
    if is_outside(account):
        cities = INDIA if account.startswith("IN") else ABROAD
        return cities[zlib.crc32(account.encode()) % len(cities)]
    return REGIONS[region_of(account)][0]


def region_of(account):
    return None if account == "ATM" or is_outside(account) else list(REGIONS)[zlib.crc32(account.encode()) % len(REGIONS)]


def customer(account, profile):
    """Made-up KYC record. Always the same for the same account."""
    r = random.Random(account)
    shop = account.startswith("SHOP")
    name = f"{r.choice(LAST)} {r.choice(['General Store', 'Electronics', 'Traders'])}" if shop else f"{r.choice(FIRST)} {r.choice(LAST)}"
    region = region_of(account)
    return {"id": account, "name": name, "number": f"XXXX XXXX {r.randrange(1000, 9999)}",
            "type": "Current" if shop else "Savings", "branch": f"Demo Bank, {REGIONS[region][0]}",
            "region": region, "mobile": f"9{r.randrange(10)}XXXXXX{r.randrange(10, 99)}",
            "kyc": "Video KYC" if profile["age"] < 60 else "Branch KYC", "age_days": profile["age"],
            "opened": (date.today() - timedelta(days=profile["age"])).strftime("%d %b %Y"),
            "idle_days": profile["idle"]}
