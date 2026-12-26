"""Follows stolen money through the network, with freezes applied."""
import networkx as nx


def replay(events, freezes):
    """freezes: {account: minute}. After that minute the account cannot send money."""
    bal = {"V": events[0][3]}
    done = []
    for t, src, dst, amt in sorted(events):
        blocked = src in freezes and freezes[src] <= t
        moved = min(amt, bal.get(src, 0))
        if moved <= 0:
            continue
        if not blocked:
            bal[src] -= moved
            bal[dst] = bal.get(dst, 0) + moved
        done.append({"t": t, "from": src, "to": dst, "amount": moved, "blocked": blocked})
    return done, bal


def outcome(events, freezes):
    _, bal = replay(events, freezes)
    total = events[0][3]
    lost = bal.get("CASH", 0)
    return {"total": total, "lost": lost, "saved": total - lost}


def race_curve(events, max_minute=35):
    """Money saved if every account on the trail is frozen at minute m."""
    accounts = {e[2] for e in events if e[2] != "CASH"}
    return [{"minute": m, "saved": outcome(events, {a: m for a in accounts})["saved"]}
            for m in range(0, max_minute + 1)]


def depths(events):
    g = nx.DiGraph([(a, b) for _, a, b, _ in events])
    return nx.single_source_shortest_path_length(g, "V")
