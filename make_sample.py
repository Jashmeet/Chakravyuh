"""Creates static/sample_payments.xlsx: 100 made-up payments with a few fraud patterns hidden inside."""
import random
from datetime import datetime, timedelta

from openpyxl import Workbook
from openpyxl.styles import Font

rng, start, rows = random.Random(11), datetime(2026, 12, 27, 10, 0, 0), []


def pay(sec, a, b, amount, extra=("", "", "", "")):
    rows.append([start + timedelta(seconds=sec), a, b, amount, *extra])


# 1: new account receives money, splits it, cash is withdrawn
pay(600, "CUST201", "MULE01", 90000, ("", "", 6, 1))
for i, part in enumerate((30000, 30000, 29000)):
    pay(625 + i * 8, "MULE01", f"MULE0{i + 2}", part)
    pay(670 + i * 9, f"MULE0{i + 2}", "ATM", part)
# 2: many strangers pay one account, which forwards the money
for i in range(6):
    pay(1500 + i * 15, f"CUST{310 + i}", "COLLECT1", 8000 + i * 500)
pay(1620, "COLLECT1", "MULE09", 52000)
# 3: a long-inactive account suddenly moves a large amount
pay(2400, "CUST415", "SLEEP07", 150000, ("", "", 900, 240))
pay(2455, "SLEEP07", "GL7781", 148000)
# everyday payments
people = [f"CUST{n}" for n in range(100, 180)] + ["IN4410", "IN4521", "GL9001"]
while len(rows) < 100:
    a, b = rng.sample(people, 2)
    pay(rng.randrange(0, 3600), a, b, rng.choice([120, 250, 499, 800, 1500, 2200, 3500, 6000, 12000]))

book = Workbook()
sheet = book.active
sheet.title = "Payments"
sheet.append(["Time", "From Account", "To Account", "Amount", "From Age Days", "From Inactive Days", "To Age Days", "To Inactive Days"])
for row in sorted(rows, key=lambda r: r[0]):
    sheet.append([None if v == "" else v for v in row])
for c in sheet[1]:
    c.font = Font(bold=True)
for letter, width in zip("ABCDEFGH", (21, 15, 14, 11, 15, 19, 13, 17)):
    sheet.column_dimensions[letter].width = width
for c in sheet["A"][1:]:
    c.number_format = "yyyy-mm-dd hh:mm:ss"
for c in sheet["D"][1:]:
    c.number_format = "#,##0"
sheet.freeze_panes = "A2"
book.save("static/sample_payments.xlsx")
