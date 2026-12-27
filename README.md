# 🌀 Chakravyuh
**Break the money maze.** Team CodeCraft · Dunesday, Track 2 (Arrakis Pulse: fraud detection)

When a UPI scam happens, the money is quickly split across "mule" accounts and withdrawn.
Chakravyuh shows that trail live, scores each account, suggests which one may move money next,
and lets an investigator freeze it in time.

> ⚠️ This is a **simulation**. All people, banks and transactions are synthetic. It does not connect to UPI or any bank.

## Features
- **Live money-trail graph** with animated transfers
- **Mule risk score (0-100)** from a Random Forest, with the signals seen in each account
- **Next-move estimate** from each account's past holding time
- **Freeze** one account or the whole trail and see how much is saved
- **Race against time** chart: money saved vs. response delay
- **Complaint draft** for the victim, including the trail
- Three scripted cases: fake KYC call, digital arrest, task scam

## District network (home page)
- **Seven region servers** for Meerut district: Siwalkhas, Sardhana, Hastinapur, Kithore, Meerut Cantt,
  Meerut City and Meerut South. Each is a separate process with its own database (`data_v3/<region>.db`),
  detector and AI model, on ports 8101-8107
- A central switch sends each payment to the sender's and receiver's region; each server analyses only its own customers
- Stop a server from the screen: the others keep working, its payments queue (in the switch's memory)
  and are processed when it returns
- Search district, constituency, account ID or name; click any account for its (synthetic) profile and history
- Place a hold on an account: further payments from it are blocked
- Four patterns: rapid forwarding, many unknown senders, new/dormant account with a large amount, splitting
- Daily report with graphs, CSV and PDF export, per-region when a region is selected

Run **without** `--reload`: `python -m uvicorn app.main:app`, then open http://127.0.0.1:8000.
On a small free host set `CHAKRAVYUH_SINGLE=1` to run all regions in one process (server stop is then simulated).

## Check a payment sheet
**Check Excel** tab: upload `.xlsx` or `.csv` (Time, From Account, To Account, Amount; optional age and
inactive days). Rows are analysed in time order using only the history inside that file. Without age and
inactive columns, the new/dormant pattern cannot be detected. `python make_sample.py` recreates the sample.

## Connecting a bank server
The bank's system sends each payment to `POST /api/transactions` with `source` set to its name, which then
appears in the header. The simulator pauses while a source is sending. Try it with:
```bash
python bank_feed.py "Demo Cooperative Bank Server"
```
Set `CHAKRAVYUH_KEY` on both sides to require an API key. The source name is whatever the sender states.
In this prototype a local account's constituency is assigned from its ID; a real deployment needs the bank's
account-to-branch directory (`app/regions.py`). Nothing is sent to RBI or any authority.

## Run it
Needs Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app
```
Open http://127.0.0.1:8000

Tests: `pip install pytest` then `python -m pytest`

## Free deployment (Render)
1. Push this folder to GitHub.
2. On render.com create a **Web Service** from the repo (Free plan).
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

The free server sleeps when idle, so open the site a few minutes before a demo.

## Architecture
```
Synthetic data -> Features -> Random Forest (risk score)
Scripted fraud -> Trace engine (with freezes) -> FastAPI -> Browser (canvas graph)
```
| File | What it does |
|---|---|
| `app/data.py` | synthetic accounts, history and fraud cases |
| `app/model.py` | behaviour features, model training, reasons |
| `app/engine.py` | follows the money, applies freezes, race curve |
| `app/node.py` | one region server: database, detector, model |
| `app/cluster.py` | switch, routing, queueing, server control |
| `app/regions.py` | constituencies and synthetic customer records |
| `app/main.py` | API |
| `static/` | UI (plain HTML, CSS, JavaScript; no build step) |

**Stack:** Python, FastAPI, scikit-learn, NetworkX, HTML Canvas.

**Model signals:** share of credits forwarded within 15 minutes, median holding time, account age,
number of senders, share of ATM withdrawals, average credit, transaction count.

## Honest limitations
- The model is trained and tested on data we generated ourselves, so its high precision and recall
  **do not show real-world accuracy**.
- Fraud cases are scripted. The next-move estimate is a simple rule based on past holding time.
- Real freezes can only be done by banks. A real system would need bank integration, privacy and
  legal safeguards, and human review to avoid freezing innocent accounts.

## Related work
RBI Innovation Hub's MuleHunter.AI works on mule-account detection, and other hackathon projects
have explored money-trail graphs. Our focus is showing the race against time to both investigator and victim.

## 2-minute demo script
1. "An elderly woman got a KYC call and lost ₹50,000." Press **Start fraud** and let it run to the end.
2. **Reset**, run again, click a red account and explain its score.
3. Press **Freeze whole trail** early: show the money saved.
4. Show the race chart: "every minute matters".
5. Make the complaint draft.

## Future scope
Bank transaction streams, cross-bank alerts, partial liens (hold only the stolen amount), Hindi voice reporting.

## Business model (proposed)
Subscription for small and co-operative banks and payment apps, priced by transaction volume.
