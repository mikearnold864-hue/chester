"""Chester's NFL model, version 1. Same maths as the version tested on 2010-2026 games."""
import numpy as np, pandas as pd
from pathlib import Path
from sklearn.linear_model import RidgeCV
from sklearn.ensemble import HistGradientBoostingRegressor
H = Path(__file__).parent / "history"
FIX = {"OAK":"LV","SD":"LAC","STL":"LA","LAR":"LA","JAC":"JAX","WSH":"WAS","ARZ":"ARI","BLT":"BAL","CLV":"CLE","HST":"HOU"}
GROUP = {"WR":"sk","TE":"sk","RB":"sk","QB":"qb","T":"ol","G":"ol","C":"ol","OL":"ol"}
fx = lambda s: s.replace(FIX)

def predict(games, season, week, team_now, player_now, injuries_now):
    """games: nflverse games table. *_now: lists of tables for seasons after the packed history.
    Returns {game_id: predicted home margin} for every unplayed game of that week that has a line."""
    g = games.dropna(subset=["spread_line"]).copy()
    g["home_team"], g["away_team"] = fx(g.home_team), fx(g.away_team)
    g = g.sort_values(["gameday", "game_id"]).reset_index(drop=True)
    up = g.home_score.isna()
    g = g[(~up & (g.season*100+g.week <= season*100+week)) | (up & (g.season == season) & (g.week == week))].reset_index(drop=True)
    if not g.home_score.isna().any(): return {}
    last = {}
    for r in g.itertuples():
        if r.home_score == r.home_score: last[r.home_team], last[r.away_team] = r.home_qb_id, r.away_qb_id
    for s in ("home", "away"):
        m = g.home_score.isna() & g[s+"_qb_id"].isna()
        g.loc[m, s+"_qb_id"] = [last[t] for t in g.loc[m, s+"_team"]]
    g["t"] = g.season*100+g.week
    cols = ["season","week","team","opponent_team","passing_epa","attempts","sacks_suffered","rushing_epa","carries","passing_interceptions","fumbles_lost_total"]
    T = pd.concat([pd.read_csv(H/"team.csv.gz"), *[x[cols] for x in team_now]]); T["team"], T["opp"] = fx(T.team), fx(T.opponent_team)
    T["pe"] = T.passing_epa/(T.attempts+T.sacks_suffered).clip(lower=1); T["re"] = T.rushing_epa/T.carries.clip(lower=1)
    T["to"] = T.passing_interceptions.fillna(0)+T.fumbles_lost_total.fillna(0)
    P = pd.concat([pd.read_csv(H/"qb.csv.gz"), *player_now]); P = P[P.attempts.fillna(0) > 0].copy()
    P["db"] = P.attempts+P.sacks_suffered.fillna(0); P["t"] = P.season*100+P.week; P["passing_epa"] = P.passing_epa.fillna(0)
    Q = {k: v.sort_values("t")[["t","db","passing_epa"]].values for k, v in P.groupby("player_id")}
    I = pd.concat([pd.read_csv(H/"injuries.csv.gz"), *injuries_now]); I["team"] = fx(I.team)
    I = I[I.report_status.isin(["Out","Doubtful"])].copy(); I["g"] = I.position.map(GROUP).fillna("df")
    IJ = I.groupby(["season","week","team","g"]).size().unstack(fill_value=0).to_dict("index")
    teams = sorted(set(g.home_team)); ix = {t: i for i, t in enumerate(teams)}; n = len(teams)
    hi, ai = g.home_team.map(ix).values, g.away_team.map(ix).values
    idx = ((g.season-1999)*22+g.week).values.astype(float); neutral = (g.location == "Neutral").values
    Tm = T.dropna(subset=["opp"]); Tm = Tm[Tm.team.isin(ix) & Tm.opp.isin(ix)]
    Ti = ((Tm.season-1999)*22+Tm.week).values.astype(float); to, td = Tm.team.map(ix).values, Tm.opp.map(ix).values
    def margin(now, hl):
        m = (idx < now) & (idx > now-66); w = .5**((now-idx[m])/hl); A = np.zeros((m.sum(), n+1)); r = np.arange(m.sum())
        A[r, hi[m]] = 1; A[r, ai[m]] = -1; A[r, n] = ~neutral[m]
        y = np.clip(g.result.values[m], -28, 28); W = A*w[:, None]; L = np.eye(n+1)*3; L[n, n] = .1
        return np.linalg.solve(A.T@W+L, W.T@y)[:n]
    def offdef(now, y, hl):
        m = (Ti < now) & (Ti > now-66) & ~np.isnan(y); w = .5**((now-Ti[m])/hl); A = np.zeros((m.sum(), 2*n)); r = np.arange(m.sum())
        A[r, to[m]] = 1; A[r, n+td[m]] = 1; mu = np.average(y[m], weights=w); W = A*w[:, None]
        s = np.linalg.solve(A.T@W+np.eye(2*n)*3, W.T@(y[m]-mu)); return s[:n], s[n:]
    def qb(q, t):
        v = Q.get(q)
        if v is None: return -.06, 0
        v = v[v[:, 0] < t]
        if not len(v): return -.06, 0
        w = .5**(np.arange(len(v))[::-1]/16); k = (w*v[:, 1]).sum()
        return ((w*v[:, 2]).sum()-.06*150)/(k+150), np.log1p(v[:, 1].sum())
    pe, ru, tu = Tm.pe.values, Tm["re"].values, Tm["to"].values.astype(float); R = []
    for now in np.unique(idx):
        if now < 23: continue
        s1, s2 = margin(now, 8), margin(now, 20); po, pd_ = offdef(now, pe, 12); ro, rd = offdef(now, ru, 12); t1, d1 = offdef(now, tu, 20)
        for k in np.flatnonzero(idx == now):
            h, a, r = hi[k], ai[k], g.iloc[k]; q1, e1 = qb(r.home_qb_id, r.t); q2, e2 = qb(r.away_qb_id, r.t)
            jh, ja = (IJ.get((r.season, r.week, x), {}) for x in (r.home_team, r.away_team))
            f = dict(i=k, home=float(not neutral[k]), m8=s1[h]-s1[a], m20=s2[h]-s2[a], pas=po[h]+pd_[a]-po[a]-pd_[h], run=ro[h]+rd[a]-ro[a]-rd[h],
                     tov=t1[h]+d1[a]-t1[a]-d1[h], qb=q1-q2, qexp=e1-e2, rest=np.clip(r.home_rest-r.away_rest, -7, 7), div=r.div_game, wk=r.week)
            f.update({"inj_"+c: jh.get(c, 0)-ja.get(c, 0) for c in ("sk","ol","df")}); R.append(f)
    X = pd.DataFrame(R).set_index("i"); F = list(X.columns); d = g.join(X, how="inner")
    tr, te = d[(d.season >= 2001) & d.result.notna()], d[d.result.isna()]
    mu, sd = tr[F].mean(), tr[F].std()+1e-9; w = .93**(season-tr.season); y = tr.result.clip(-35, 35)
    a = RidgeCV(np.logspace(0, 4, 20)).fit((tr[F]-mu)/sd, y, w).predict((te[F]-mu)/sd)
    b = HistGradientBoostingRegressor(max_depth=3, learning_rate=.03, max_iter=200, min_samples_leaf=60, l2_regularization=10, random_state=0).fit(tr[F], y, w).predict(te[F])
    return dict(zip(te.game_id, (a+b)/2))
