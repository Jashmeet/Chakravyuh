# 🌀 Chakravyuh
**Break the money maze.** Team CodeCraft · Dunesday, Track 2 (Arrakis Pulse: fraud detection)

Live detection of suspicious payments for a Delhi NCR bank network.

> ⚠️ This is a **simulation**. All customers, accounts and payments are synthetic. It is not connected to RBI, UPI or any bank.

## Which payments go to the suspected list?
Every payment is checked against four patterns. **If even one matches, the payment is listed.**

| Pattern | Rule | Which account is flagged |
|---|---|---|
| **Rapid forwarding** | Received ₹5,000 or more, and sent at least 80% of it onward within 2 minutes | the one sending it onward |
| **Many unknown senders** | 5 or more first-time senders pay one account within 10 minutes | the receiver |
| **New or dormant account** | A single payment of ₹40,000 or more, and the account is under 30 days old or was inactive for over 90 days | sender or receiver |
| **Splitting** | Received ₹10,000 or more (last 10 minutes), then sent at least 80% of it to 3 or more accounts within 5 minutes | the one splitting |

### Examples
| Payment | Suspected? |
|---|---|
| ₹50,000 arrives and ₹48,000 leaves after 40 seconds | Yes: rapid forwarding |
| ₹90,000 sent to a 6-day-old account | Yes: new account |
| ₹90,000 sent to a 2-year-old active account | No |
| A shop gets payments from 6 new customers in 10 minutes | Yes, although it may be genuine (false alarm) |
| ₹800 sent to a friend | No |

### Severity and AI score
The **rules** decide whether a payment is listed. A Random Forest model then gives a score from 0 to 100.
- **HIGH:** two or more patterns on the same account, or score 80 and above
- **MEDIUM:** score 50 to 79
- **LOW:** score below 50

Suspected does **not** mean proven fraud. A person must review it (Confirm fraud / False alarm).

## Features
- Live list of all payments (left) and suspected ones with reasons (right)
- Delhi NCR: 37 districts and 182 assembly constituencies, browsed as state → district → constituency
- One server per state (Delhi, Uttar Pradesh, Haryana, Rajasthan), each with its own database and model
- Stop a state server: the others keep working, its payments queue and are processed when it returns
- Payments to and from the rest of India and abroad, with a per-area destination dropdown
- Search by state, district, constituency, account ID or name; account profile, history and hold
- Excel/CSV upload check, simulated regulator inbox, daily report with CSV and PDF export
- Shows the name of a connected bank server

## Run it
Needs Python 3.10 or newer.
```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app
```
Open http://127.0.0.1:8000 (do not use `--reload`). The state servers use ports 8101-8104.
Data is stored in `data_ncr/`; delete it to start fresh. The seven-day history on first run is simulated.
On a small free host set `CHAKRAVYUH_SINGLE=1` and `CHAKRAVYUH_PASSWORD` (server stop is then only simulated).

Tests: `python -m pip install pytest httpx` then `python -m pytest`

## Connecting a bank server
The bank's system sends each payment to `POST /api/transactions`:
```json
{"sender": "U1005", "receiver": "NEW99", "amount": 90000, "new_account": true, "source": "Demo Cooperative Bank Server"}
```
To try it: `python bank_feed.py "Demo Cooperative Bank Server"`. The simulator pauses while a source is sending.
Payments from another computer are accepted only with a key: set `CHAKRAVYUH_KEY` on both sides.

## Check a payment sheet
**Check Excel** tab. Columns: Time, From Account, To Account, Amount. Optional: From/To Age Days and
From/To Inactive Days (without them the new/dormant pattern cannot be detected).

## Security
- By default only this computer can open the site
- To allow others (same Wi-Fi or a host like Render) set `CHAKRAVYUH_PASSWORD`; the browser then asks to sign in
- Requests coming from other websites are blocked; state servers accept only the central server's secret token
- Upload size and unpacked size are limited
- Still missing for real use: HTTPS, individual user accounts and roles, rate limiting, encrypted database

## Geography note
District grouping follows the NCR district list, using the older Alwar and Bharatpur boundaries. Placement of
some Delhi seats in the 13 new districts is approximate. Verify against official records before real use.

## Project files
| File | What it does |
|---|---|
| `app/live.py` | the four patterns, model training, traffic simulator |
| `app/node.py` | one state server |
| `app/cluster.py` | switch, routing, queueing, server control |
| `app/regions.py` | NCR geography and synthetic customers |
| `app/security.py` | who may access the site |
| `app/upload.py` | Excel/CSV check |
| `app/main.py` | API |
| `static/` | interface (HTML, CSS, JavaScript) |

**Stack:** Python, FastAPI, scikit-learn, SQLite, HTML Canvas.

## Limitations
- The model is trained on data we generated, so it does not show real-world accuracy.
- The patterns can be avoided (for example by waiting longer) and can flag genuine payments.
- A real deployment needs the bank's account and branch data, login, HTTPS, security audit and legal approval.
- The waiting queue is held in memory and is lost if the main server stops.

## Related work
RBI Innovation Hub's MuleHunter.AI works on mule-account detection.## Put it online (Vercel)
Push to GitHub, import the repo on vercel.com and press **Deploy**. No settings are needed.
Then open the site and press **Start live simulation**.
Data lives in temporary storage and resets when the server restarts.

## Security
- A hosted demo is open to anyone with the link. Set `CHAKRAVYUH_PASSWORD` to require sign-in
- The bank feed from another computer needs `CHAKRAVYUH_KEY`
- Rate limits, input validation, upload limits and security headers are in place
- Still missing for real use: individual accounts and roles, a shared database, shared rate limiting

## Geography note
District grouping follows the NCR district list, using the older Alwar and Bharatpur boundaries. Placement of
some Delhi seats in the 13 new districts is approximate. Verify against official records before real use.

## Project files
| File | What it does |
|---|---|
| `app/live.py` | the four patterns, model training, traffic simulator |
| `app/node.py` | one state server |
| `app/cluster.py` | switch, routing, queueing, server control |
| `app/regions.py` | NCR geography and synthetic customers |
| `app/security.py` | who may access the site |
| `app/upload.py` | Excel/CSV check |
| `app/main.py` | API |
| `static/` | interface (HTML, CSS, JavaScript) |

**Stack:** Python, FastAPI, scikit-learn, SQLite, HTML Canvas.

## Limitations
- The model is trained on data we generated, so it does not show real-world accuracy.
- The patterns can be avoided (for example by waiting longer) and can flag genuine payments.
- A real deployment needs the bank's account and branch data, login, HTTPS, security audit and legal approval.
- The waiting queue is held in memory and is lost if the main server stops.

## Related work
RBI Innovation Hub's MuleHunter.AI works on mule-account detection.

## About the data
We do not have real bank data yet, so for now Chakravyuh runs on fake (simulated) data.
