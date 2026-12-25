"""Chester: paper picks only. Each run does whatever is due, then stops.
  1. Grade: fill in finals and closing lines for finished games.
  2. Preview: once a day, show this week's likely picks.
  3. Lock: from 9 AM ET on game day (3 hours before earlier kickoffs), save each bot's pick for good.
A locked pick is never changed. If data is missing or old, Chester waits, and skips the pick at kickoff.
This program has no login for, or connection to, any sportsbook or exchange."""
import copy, io, json, os, sys, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
ET = ZoneInfo("America/New_York"); HERE = Path(__file__).parent; DATA = HERE/"data.json"
RAW = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
REL = "https://github.com/nflverse/nflverse-data/releases/download/"
FIRST = (2026, 17)          # week 16 spread picks were made by hand: only its wind picks and grading are automatic
PACKED = 2025               # last season inside history/
MAX_LINE_AGE_H = 3.0        # longest normal gap measured in the line file was 2.3 hours
WIND_MPH, GAP_TWO, GAP_FOUR = 10.0, 2.0, 4.0      # bot rules, fixed Dec 24, 2026
SHOW = {"JAX":"JAC", "LA":"LAR"}
OUTDOOR = {"BAL00":(39.278,-76.623),"BOS00":(42.0909,-71.2643),"BUF00":(42.7738,-78.7870),"CAR00":(35.2258,-80.8528),"CHI98":(41.8623,-87.6167),
 "CIN00":(39.0955,-84.5161),"CLE00":(41.5061,-81.6995),"DEN00":(39.7439,-105.0201),"GNB00":(44.5013,-88.0622),"JAX00":(30.3239,-81.6373),"KAN00":(39.049,-94.484),
 "MIA00":(25.9580,-80.2389),"NAS00":(36.1665,-86.7713),"NYC01":(40.814,-74.075),"PHI00":(39.9008,-75.1675),"PIT00":(40.4468,-80.0158),"SEA00":(47.5952,-122.3316),
 "SFO01":(37.4030,-121.9700),"TAM00":(27.9759,-82.5033),"WAS00":(38.9077,-76.8645)}

class Live:
    """Every outside source, in one place, so tests can swap it."""
    def now(self): return datetime.now(ET)
    def get(self, url, headers=None):
        h = {"User-Agent": "chester-paper-picks (github.com/%s)" % os.environ.get("GITHUB_REPOSITORY", "chester"), **(headers or {})}
        for i in range(3):
            try: return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60).read()
            except urllib.error.HTTPError as e:
                if e.code == 404 or i == 2: raise
            except OSError:
                if i == 2: raise
    def games(self): return pd.read_csv(io.BytesIO(self.get(RAW)), low_memory=False)
    def line_time(self):
        tok = os.environ.get("GITHUB_TOKEN"); h = {"Authorization": "Bearer "+tok} if tok else {}
        j = json.loads(self.get("https://api.github.com/repos/nflverse/nfldata/commits?path=data/games.csv&per_page=1", h))
        return datetime.fromisoformat(j[0]["commit"]["committer"]["date"].replace("Z", "+00:00")).astimezone(ET)
    def season_files(self, seasons):
        out = ([], [], [])
        for y in seasons:
            for lst, path in zip(out, (f"stats_team/stats_team_week_{y}.csv", f"stats_player/stats_player_week_{y}.csv", f"injuries/injuries_{y}.csv")):
                try: lst.append(pd.read_csv(io.BytesIO(self.get(REL+path)), low_memory=False).assign(season=y))
                except urllib.error.HTTPError as e:
                    if e.code != 404: raise
        return out
    def wind(self, lat, lon, kick):
        """Average National Weather Service wind over four hours from the kickoff hour. None if missing or old."""
        p = json.loads(self.get(f"https://api.weather.gov/points/{lat},{lon}"))["properties"]
        f = json.loads(self.get(p["forecastHourly"]))["properties"]
        made = datetime.fromisoformat((f.get("updateTime") or f["generatedAt"]).replace("Z", "+00:00"))
        if self.now()-made > timedelta(hours=24): return None
        return four_hours(f["periods"], kick)

def four_hours(periods, kick):
    start = kick.replace(minute=0, second=0); want = {(start+timedelta(hours=i)).astimezone(timezone.utc) for i in range(4)}; got = {}
    for q in periods:
        t = datetime.fromisoformat(q["startTime"]).astimezone(timezone.utc)
        if t in want: got[t] = max(float(x) for x in q["windSpeed"].replace("mph", "").replace("to", " ").split())
    return round(sum(got.values())/4, 1) if len(got) == 4 else None

num = lambda x: None if pd.isna(x) else float(x)
def plain(x):
    x = num(x); return None if x is None else int(x) if x == int(x) else x
name = lambda t: SHOW.get(t, t)
key = lambda r: f"{r.season}-{int(r.week):02d}-{name(r.away_team)}-{name(r.home_team)}"
def kick(r): return datetime.fromisoformat(f"{r.gameday}T{r.gametime}").replace(tzinfo=ET)
def lock_time(k): return min(k.replace(hour=9, minute=0), k-timedelta(hours=3))
WEEKS = {"WC":"Wild card round","DIV":"Divisional round","CON":"Conference championships","SB":"Super Bowl"}

def make_picks(e, r, model, at, status):
    """The three bots' rules. Returns (picks, notes)."""
    P, notes = [], []
    if model is not None and e["line"] is not None:
        gap = model-float(r.spread_line); home = gap > 0; odds = plain(r.home_spread_odds if home else r.away_spread_odds)
        if abs(gap) >= GAP_TWO:
            if odds is None: notes.append("Spread odds were missing")
            else:
                pk = dict(game=e["id"], kind="spread", side=e["home"] if home else e["away"], line=plain(-r.spread_line if home else r.spread_line), odds=odds, status=status, at=at)
                P += [dict(bot=b, **pk) for b, lo in (("two", GAP_TWO), ("four", GAP_FOUR)) if abs(gap) >= lo]
    if e["wind"] is not None and e["wind"] >= WIND_MPH:
        odds = plain(r.under_odds)
        if odds is None or e["total"] is None: notes.append("Total or under odds were missing")
        else: P.append(dict(bot="wind", game=e["id"], kind="under", side="under", line=e["total"], odds=odds, status=status, at=at))
    return P, notes

def wind_only(src, D, rows, byid, now, stamp, log):
    """Week 16: official wind reading on game day. Never touches the hand-made spread picks."""
    for i, e in byid.items():
        r = rows.get(i)
        if e["week"] != "2026-16" or r is None or r.roof != "outdoors" or e["windStatus"] == "official" or num(r.home_score) is not None: continue
        k = kick(r); mine = [p for p in D["picks"] if p["game"] == i and p["bot"] == "wind" and p["status"] != "locked"]
        if now < lock_time(k): continue
        e.pop("wait", None); w = why = None
        if now < k:
            try: age = (now-src.line_time()).total_seconds()/3600
            except Exception as x: age = None; log.append(f"line age unknown: {x}")
            if age is None or age > MAX_LINE_AGE_H: why = "The betting line was too old"
            else:
                try: w = src.wind(*OUTDOOR[r.stadium_id], k)
                except Exception as x: log.append(f"wind {i}: {x}")
                if w is None: why = "Waiting for a wind forecast"
            if why: e["wait"] = why; log.append(f"waiting {i}: {why}"); continue
            probe = dict(e, wind=w, total=plain(r.total_line)); P, notes = make_picks(probe, r, None, stamp, "locked")
            D["picks"] = [p for p in D["picks"] if p not in mine]+P; e.update(wind=w, windStatus="official")
            if notes: e["skip"] = ". ".join(notes)
            log.append(f"wind reading {i}: {w} mph, {len(P)} picks")
        elif not e.get("skip"):
            D["picks"] = [p for p in D["picks"] if p not in mine]; e["skip"] = "No official wind reading before kickoff"; log.append("missed wind "+i)

def run(src, D):
    now = src.now(); stamp = now.isoformat(timespec="seconds"); old = copy.deepcopy(D); log = []
    G = src.games(); G = G[G.season >= 2026] if len(G) else G
    byid = {e["id"]: e for e in D["games"]}; rows = {key(r): r for r in G.itertuples()}
    # 1. grade
    for i, e in byid.items():
        r = rows.get(i)
        if r is not None and e["homeScore"] is None and num(r.home_score) is not None:
            e.update(homeScore=int(r.home_score), awayScore=int(r.away_score), closeLine=plain(r.spread_line), closeTotal=plain(r.total_line)); log.append("final "+i)
    # 2. current week
    todo = [r for r in rows.values() if num(r.home_score) is None and kick(r) > now-timedelta(hours=8)]
    if todo and min((r.season, r.week) for r in todo) >= FIRST:
        season, week = min((r.season, r.week) for r in todo); wk = [r for r in rows.values() if (r.season, r.week) == (season, week)]
        near = min(kick(r) for r in todo if r.week == week and r.season == season) < now+timedelta(days=8)
        tag = f"{season}-{week:02d}"
        fresh_day = D.get("previewDay") != now.date().isoformat() and now.hour >= 8
        open_ = [r for r in wk if not byid.get(key(r), {}).get("done") and num(r.home_score) is None and kick(r) > now]
        due = [r for r in open_ if now >= lock_time(kick(r))]
        started = [r for r in wk if key(r) in byid and not byid[key(r)].get("done") and kick(r) <= now]
        for r in started:                                   # kicked off without a lock
            e = byid[key(r)]; e["done"] = True; e["skip"] = e.get("wait") or "Chester did not run in time"; e.pop("wait", None)
            D["picks"] = [p for p in D["picks"] if p["game"] != e["id"] or p["status"] == "locked"]; log.append("missed "+e["id"])
        if near and open_ and (due or fresh_day or D["week"] != tag):
            from model import predict
            t, p, j = src.season_files(range(PACKED+1, season+1)); wait = None
            have = max((int(x.week[x.season == season].max()) for x in t if (x.season == season).any()), default=0)
            if week > 1 and have < week-1: wait = "Last week's stats were not out yet"
            m = predict(src.all_games(), season, week, t, p, j) if not wait else {}
            try: age = (now-src.line_time()).total_seconds()/3600
            except Exception as x: age = None; log.append(f"line age unknown: {x}")
            D.update(week=tag, weekName=WEEKS.get(wk[0].game_type, f"Week {week}"), previewDay=now.date().isoformat() if now.hour >= 8 else D.get("previewDay"))
            for r in sorted(open_, key=kick):
                i = key(r); k = kick(r); final = r in due; notes = []; mod = m.get(r.game_id)
                e = byid.get(i) or dict(id=i, week=tag, homeScore=None, awayScore=None, closeLine=None, closeTotal=None)
                if i not in byid: D["games"].append(e); byid[i] = e
                e.update(home=name(r.home_team), away=name(r.away_team), kick=k.isoformat(), line=plain(r.spread_line), total=plain(r.total_line), chester=None if mod is None else round(float(mod), 2))
                w, ws = None, "roof"
                if r.roof == "outdoors":
                    ws = "no reading"
                    if r.location != "Neutral" and k.hour >= 12 and r.stadium_id in OUTDOOR:
                        try: w = src.wind(*OUTDOOR[r.stadium_id], k)
                        except Exception as x: log.append(f"wind {i}: {x}")
                        if w is not None: ws = "official" if final else "preview"
                e.update(wind=w, windStatus=ws)
                hold = wait or (None if e["line"] is not None else "No betting line yet") or ("Chester had no prediction" if mod is None else None)
                if final and not hold: hold = "Could not confirm how old the line was" if age is None else f"The line was {age:.0f} hours old" if age > MAX_LINE_AGE_H else None
                ready = final and not hold
                if ready and ws == "no reading" and r.location != "Neutral" and k.hour >= 12 and k-now > timedelta(minutes=75): ready = False; hold = "Waiting for a wind forecast"
                D["picks"] = [q for q in D["picks"] if q["game"] != i or q["status"] == "locked"]
                P, notes = make_picks(e, r, mod, stamp, "locked" if ready else "preview"); D["picks"] += P
                if age is not None and age <= MAX_LINE_AGE_H:      # side test: what if each pick had been locked the first time it showed up?
                    E = D.setdefault("early", []); seen = {(q["bot"], q["game"]) for q in E}
                    E += [dict(q, status="early", chester=e["chester"], wind=e["wind"]) for q in P if (q["bot"], q["game"]) not in seen]
                e.pop("wait", None); e.pop("skip", None)
                if ready:
                    e["done"] = True; log.append(f"locked {i}: {len(P)} picks")
                    if ws == "no reading": notes.append("No wind forecast, so the Wind Bot sat out")
                    if notes: e["skip"] = ". ".join(notes)
                elif final: e["wait"] = hold; log.append(f"waiting {i}: {hold}")
            D["note"] = "Lines, odds and results from nflverse."; D["linesAt"] = None if age is None else (now-timedelta(hours=age)).isoformat(timespec="seconds")
    if todo and min((r.season, r.week) for r in todo) == (2026, 16): wind_only(src, D, rows, byid, now, stamp, log)
    # 3. a locked pick can never change, and no lock may be dated after kickoff
    was = [p for p in old["picks"] if p["status"] == "locked"]; isnow = [p for p in D["picks"] if p["status"] == "locked"]
    assert all(p in isnow for p in was), "a locked pick changed: nothing saved"
    assert D.get("early", [])[:len(old.get("early", []))] == old.get("early", []), "an early pick changed: nothing saved"
    for p in isnow:
        if p not in was: assert datetime.fromisoformat(p["at"]) < datetime.fromisoformat(byid[p["game"]]["kick"]), "late lock: nothing saved"
    changed = D != old
    if changed or D.get("updated", "")[:10] != stamp[:10]: D["updated"] = stamp; changed = True
    return changed, log

def next_due(rows, D, now):
    """When something is next worth doing: a lock, a retry, or a final score. None if nothing is in sight."""
    byid = {e["id"]: e for e in D["games"]}; T = []
    for i, r in rows.items():
        e = byid.get(i, {}); k = kick(r); auto = (r.season, r.week) >= FIRST
        if (not auto and (r.season, r.week) != (2026, 16)) or e.get("homeScore") is not None: continue
        if k > now:
            need = not e.get("done") if auto else r.roof == "outdoors" and e.get("windStatus") != "official"
            if need: T.append(max(lock_time(k)+timedelta(minutes=2), now+timedelta(minutes=20)) if now >= lock_time(k) else lock_time(k)+timedelta(minutes=2))
        if now < k+timedelta(hours=8): T.append(max(k+timedelta(hours=3), now+timedelta(minutes=10)))
    return min(T, default=None)

class Source(Live):
    def games(self): self._g = Live.games(self); return self._g
    def all_games(self): return self._g

if __name__ == "__main__":
    D = json.loads(DATA.read_text())
    if "--next" in sys.argv:                    # seconds until something is due, for watch.py
        s = Source(); g = s.games(); n = s.now(); t = next_due({key(r): r for r in g[g.season >= 2026].itertuples()}, D, n)
        print("none" if t is None else int((t-n).total_seconds())); sys.exit()
    changed, log = run(Source(), D)
    if "--check" in sys.argv: D["updated"] = datetime.now(ET).isoformat(timespec="seconds"); changed = True   # proves saving works
    print("\n".join(log) or "nothing due")
    if changed: DATA.write_text(json.dumps(D, indent=1)+"\n")
    print("saved" if changed else "no change")
    if "--check" in sys.argv:
        s = Source(); k = s.now().replace(minute=0, second=0, microsecond=0)+timedelta(hours=6)
        print("line file age, hours:", round((s.now()-s.line_time()).total_seconds()/3600, 2)); print("Chicago wind in 6 hours:", s.wind(41.8623, -87.6167, k))
        from model import predict
        g = s.games(); u = g[(g.season >= 2026) & g.home_score.isna() & g.spread_line.notna()].sort_values(["season", "week"])
        if len(u):
            y, w = int(u.season.iloc[0]), int(u.week.iloc[0]); m = predict(g, y, w, *s.season_files(range(PACKED+1, y+1)))
            print("model:", {k: round(float(v), 1) for k, v in m.items()})
