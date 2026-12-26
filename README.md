# 🌀 Chakravyuh
**Paise ka chakravyuh todo.** Team CodeCraft · Dunesday, Track 2 (Arrakis Pulse: fraud detection)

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

## Run it
Needs Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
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
1. "Dadi ko KYC call aaya, ₹50,000 gaye." Press **Fraud shuru karo** and let it run to the end.
2. **Reset**, run again, click a red account and explain its score.
3. Press **Poora jaal freeze** early: show the money saved.
4. Show the race chart: "har minute ki keemat".
5. Make the complaint draft.

## Future scope
Bank transaction streams, cross-bank alerts, partial liens (hold only the stolen amount), Hindi voice reporting.

## Business model (proposed)
Subscription for small and co-operative banks and payment apps, priced by transaction volume.
