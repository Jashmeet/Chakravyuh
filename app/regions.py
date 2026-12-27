"""NCR geography (state > district > assembly constituency) and a synthetic customer directory.
District grouping follows the NCR district list; Delhi's placement of some seats in its 13 new districts
is approximate. Verify against official records before any real use."""
import random
import zlib
from datetime import date, timedelta

GEO = {
    "up": ("Uttar Pradesh", {
        "Meerut": "Siwalkhas|Sardhana|Hastinapur|Kithore|Meerut Cantt|Meerut City|Meerut South",
        "Ghaziabad": "Loni|Muradnagar|Sahibabad|Ghaziabad|Modinagar",
        "Gautam Buddha Nagar": "Noida|Dadri|Jewar",
        "Hapur": "Dhaulana|Hapur|Garhmukteshwar",
        "Baghpat": "Chhaprauli|Baraut|Baghpat",
        "Bulandshahr": "Sikandrabad|Bulandshahr|Syana|Anupshahr|Debai|Shikarpur|Khurja",
        "Muzaffarnagar": "Budhana|Charthawal|Purqazi|Muzaffarnagar|Khatauli|Meerapur",
        "Shamli": "Kairana|Thana Bhawan|Shamli"}),
    "delhi": ("Delhi", {
        "Central Delhi": "Patel Nagar|Karol Bagh|Rajinder Nagar|Moti Nagar",
        "Old Delhi": "Sadar Bazar|Chandni Chowk|Matia Mahal|Ballimaran",
        "Central North Delhi": "Shakur Basti|Shalimar Bagh|Model Town|Wazirpur|Tri Nagar",
        "East Delhi": "Gandhi Nagar|Vishwas Nagar|Patparganj|Krishna Nagar|Laxmi Nagar|Trilokpuri|Kondli",
        "New Delhi": "New Delhi|Delhi Cantonment|R K Puram",
        "North Delhi": "Burari|Adarsh Nagar|Badli|Timarpur",
        "North East Delhi": "Karawal Nagar|Gokalpur|Ghonda|Shahdara|Mustafabad|Seelampur|Babarpur|Rohtas Nagar|Seemapuri",
        "North West Delhi": "Kirari|Nangloi Jat|Rohini|Sultanpur Majra|Mangolpuri|Rithala",
        "Outer North Delhi": "Mundka|Narela|Bawana",
        "South Delhi": "Chhatarpur|Malviya Nagar|Deoli|Mehrauli|Ambedkar Nagar|Sangam Vihar|Greater Kailash",
        "South East Delhi": "Jangpura|Kalkaji|Badarpur|Kasturba Nagar|Tughlakabad|Okhla",
        "South West Delhi": "Najafgarh|Matiala|Dwarka|Bijwasan|Palam",
        "West Delhi": "Vikaspuri|Janakpuri|Rajouri Garden|Uttam Nagar|Tilak Nagar|Hari Nagar|Madipur"}),
    "haryana": ("Haryana", {
        "Faridabad": "Prithla|Faridabad NIT|Badkhal|Ballabgarh|Faridabad|Tigaon",
        "Gurugram": "Pataudi|Badshahpur|Gurugram|Sohna",
        "Nuh": "Nuh|Ferozepur Jhirka|Punahana",
        "Palwal": "Hathin|Hodal|Palwal",
        "Rohtak": "Meham|Garhi Sampla-Kiloi|Rohtak|Kalanaur",
        "Sonipat": "Ganaur|Rai|Kharkhauda|Sonipat|Gohana|Baroda",
        "Jhajjar": "Bahadurgarh|Badli|Jhajjar|Beri",
        "Panipat": "Panipat Rural|Panipat City|Israna|Samalkha",
        "Rewari": "Bawal|Kosli|Rewari",
        "Mahendragarh": "Ateli|Mahendragarh|Narnaul|Nangal Chaudhry",
        "Bhiwani": "Loharu|Bhiwani|Tosham|Bawani Khera",
        "Charkhi Dadri": "Badhra|Dadri",
        "Jind": "Julana|Safidon|Jind|Uchana Kalan|Narwana",
        "Karnal": "Nilokheri|Indri|Karnal|Gharaunda|Assandh"}),
    "rajasthan": ("Rajasthan", {
        "Alwar": "Tijara|Kishangarh Bas|Mundawar|Behror|Bansur|Thanagazi|Alwar Rural|Alwar Urban|Ramgarh|Rajgarh-Laxmangarh|Kathumar",
        "Bharatpur": "Kaman|Nagar|Deeg-Kumher|Bharatpur|Nadbai|Weir|Bayana"}),
}
slug = lambda name: name.lower().replace(" ", "-")
STATES = {key: name for key, (name, _) in GEO.items()}
DISTRICTS, CONS = {}, {}  # id -> (name, parent id)
for state, (_, districts) in GEO.items():
    for dname, seats in districts.items():
        did = "d-" + slug(dname)
        DISTRICTS[did] = (dname, state)
        for seat in seats.split("|"):
            CONS[f"{slug(dname)}.{slug(seat)}"] = (seat, did)
IDS = list(CONS)

INDIA = ["Mumbai", "Lucknow", "Jaipur", "Bengaluru", "Kolkata", "Chandigarh", "Pune", "Hyderabad", "Ahmedabad", "Patna"]
ABROAD = ["Dubai, UAE", "Singapore", "London, UK", "Toronto, Canada", "Kathmandu, Nepal", "Hong Kong"]
FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Sana", "Vikram", "Isha", "Arjun", "Neha", "Imran", "Pooja",
         "Harpreet", "Lakshmi", "Manoj", "Farah", "Nitin", "Ritu", "Sandeep", "Kavita", "Aslam", "Sunita"]
LAST = ["Sharma", "Verma", "Tyagi", "Chaudhary", "Khan", "Saini", "Gupta", "Jain", "Malik", "Rana", "Siddiqui", "Pal"]


def state_of(con):
    return DISTRICTS[CONS[con][1]][1] if con else None


def name_of(key):
    if not key:
        return "Delhi NCR"
    return STATES.get(key) or (DISTRICTS.get(key) or CONS[key])[0]


def members(key):
    """All constituency ids inside a scope: '' (all NCR), a state, a district or one constituency."""
    if not key:
        return set(IDS)
    if key in CONS:
        return {key}
    if key in DISTRICTS:
        return {c for c, (_, d) in CONS.items() if d == key}
    return {c for c in IDS if state_of(c) == key}


def child_of(con, scope):
    """Which box on the screen a constituency belongs to when `scope` is being viewed."""
    if not scope:
        return state_of(con)
    if scope in STATES:
        return CONS[con][1]
    return con


def children(scope):
    if not scope:
        return list(STATES)
    if scope in STATES:
        return [d for d, (_, s) in DISTRICTS.items() if s == scope]
    district = scope if scope in DISTRICTS else CONS[scope][1]
    return [c for c, (_, d) in CONS.items() if d == district]


def is_outside(account):
    """Accounts outside NCR. In the demo their IDs start with IN (India) or GL (abroad)."""
    return account[:2] in ("IN", "GL") and account[2:].isdigit()


def region_of(account):
    """Constituency of an account. A real deployment would use the bank's account-to-branch list."""
    return None if account == "ATM" or is_outside(account) else IDS[zlib.crc32(account.encode()) % len(IDS)]


def place_of(account):
    if account == "ATM":
        return "ATM"
    if is_outside(account):
        cities = INDIA if account.startswith("IN") else ABROAD
        return cities[zlib.crc32(account.encode()) % len(cities)]
    name, district = CONS[region_of(account)]
    return f"{name}, {DISTRICTS[district][0]}"


def customer(account, profile):
    """Made-up KYC record. Always the same for the same account."""
    r = random.Random(account)
    shop = account.startswith("SHOP")
    name = f"{r.choice(LAST)} {r.choice(['General Store', 'Electronics', 'Traders'])}" if shop else f"{r.choice(FIRST)} {r.choice(LAST)}"
    return {"id": account, "name": name, "number": f"XXXX XXXX {r.randrange(1000, 9999)}",
            "type": "Current" if shop else "Savings", "branch": f"Demo Bank, {place_of(account)}",
            "mobile": f"9{r.randrange(10)}XXXXXX{r.randrange(10, 99)}",
            "kyc": "Video KYC" if profile["age"] < 60 else "Branch KYC", "age_days": profile["age"],
            "opened": (date.today() - timedelta(days=profile["age"])).strftime("%d %b %Y"),
            "idle_days": profile["idle"]}
