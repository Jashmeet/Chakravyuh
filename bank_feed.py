"""Pretends to be a bank's server and pushes payments to Chakravyuh.
Usage:  python bank_feed.py "My Cooperative Bank Server" [http://127.0.0.1:8000]"""
import json
import os
import random
import sys
import time
import urllib.request

name = sys.argv[1] if len(sys.argv) > 1 else "Demo Cooperative Bank Server"
url = (sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000") + "/api/transactions"
print(f"Sending as '{name}'. Press Ctrl+C to stop.")
while True:
    other = random.choice([f"U{random.randint(1001, 1300)}", f"IN{random.randint(1300, 1400)}", f"GL{random.randint(1470, 1520)}"])
    body = {"sender": f"U{random.randint(1001, 1300)}", "receiver": other, "amount": random.randint(50, 8000), "source": name}
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "X-API-Key": os.getenv("CHAKRAVYUH_KEY", "")})
    urllib.request.urlopen(request, timeout=10).read()
    print(body["sender"], "->", body["receiver"], body["amount"])
    time.sleep(1)
