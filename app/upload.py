"""Checks an uploaded Excel/CSV sheet of payments for the four fraud patterns."""
import csv
import io
import zipfile
from datetime import datetime, time as clock

from .live import Detector

NAMES = {
    "time": ["time", "date time", "datetime", "timestamp", "date"],
    "src": ["from account", "from", "sender", "debit account"],
    "dst": ["to account", "to", "receiver", "credit account", "beneficiary"],
    "amount": ["amount", "amount (inr)", "amount (rs)"],
    "src_age": ["from age days"], "src_idle": ["from inactive days"],
    "dst_age": ["to age days"], "dst_idle": ["to inactive days"],
}
FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M",
           "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%H:%M:%S", "%H:%M"]


def _table(data, name):
    try:
        if name.lower().endswith(".csv"):
            return list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        from openpyxl import load_workbook
        if sum(f.file_size for f in zipfile.ZipFile(io.BytesIO(data)).infolist()) > 50_000_000:
            raise ValueError  # a small file that unpacks into a huge one
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        return [list(r) for r in sheet.iter_rows(values_only=True, max_row=5002)]
    except Exception:
        raise ValueError("Could not read the file. Upload a normal .xlsx or .csv sheet.")


def _when(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, clock):
        return datetime.combine(datetime(2000, 1, 1), value)
    for f in FORMATS:
        try:
            d = datetime.strptime(str(value).strip(), f)
            return d.replace(year=2000) if d.year == 1900 else d
        except ValueError:
            pass
    raise ValueError


def analyse(data, name, model):
    table = _table(data, name)
    if len(table) < 2:
        raise ValueError("The sheet has no payments")
    if len(table) > 5001:
        raise ValueError("Use at most 5000 payments per sheet")
    header = [str(h or "").strip().lower() for h in table[0]]
    col = {key: header.index(n) for key, options in NAMES.items() for n in options if n in header}
    missing = [k for k in ("time", "src", "dst", "amount") if k not in col]
    if missing:
        raise ValueError("Missing columns. Needed: Time, From Account, To Account, Amount")

    def cell(row, key):
        i = col.get(key)
        return row[i] if i is not None and i < len(row) else None

    payments, skipped, profiles = [], [], {}
    for number, row in enumerate(table[1:], start=2):
        if not any(v not in (None, "") for v in row):
            continue
        try:
            when = _when(cell(row, "time"))
            src, dst = (str(cell(row, k) or "").strip().upper() for k in ("src", "dst"))
            amount = round(float(str(cell(row, "amount")).replace(",", "").replace("₹", "")))
            if not src or not dst or src == dst or src == "ATM" or not 0 < amount <= 10**10:
                raise ValueError
            for acc, side in ((src, "src"), (dst, "dst")):
                if acc != "ATM":
                    age, idle = cell(row, side + "_age"), cell(row, side + "_idle")
                    old = profiles.get(acc, {"age": 700, "idle": 1})
                    profiles[acc] = {"age": int(float(age)) if age not in (None, "") else old["age"],
                                     "idle": int(float(idle)) if idle not in (None, "") else old["idle"]}
        except (ValueError, TypeError, OverflowError):
            skipped.append(number)
            continue
        payments.append((when, number, src, dst, amount))

    detector, rows = Detector(profiles), []
    for when, number, src, dst, amount in sorted(payments):  # in time order, as it would happen live
        hits = detector.check(when.timestamp(), src, dst, amount)
        signals = sorted({s for _, sig, _, _ in hits for s in sig})
        score = max((round(float(model.predict_proba([n])[0][1]) * 100) for _, _, n, _ in hits), default=0)
        rows.append({"row": number, "time": when.strftime("%H:%M:%S"), "from": src, "to": dst, "amount": amount,
                     "suspicious": bool(hits), "score": score,
                     "severity": "" if not hits else "HIGH" if len(signals) >= 2 or score >= 80 else "MEDIUM" if score >= 50 else "LOW",
                     "reasons": [f"{acc}: {why}" for acc, _, _, reasons in hits for why in reasons]})
    rows.sort(key=lambda r: r["row"])
    flagged = [r for r in rows if r["suspicious"]]
    return {"total": len(rows), "flagged": len(flagged), "amount_flagged": sum(r["amount"] for r in flagged),
            "skipped": skipped[:20], "rows": rows}
