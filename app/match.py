"""Metrica Sample_Game_1 as a replayed live feed.

Hard rule: every public method takes the replay time `t` (seconds) and only looks at
frames/events that have finished by `t`. Nothing after `t` leaks out, except through
`resolve_*` helpers used by the prediction engine once the replay has reached the deadline.

Coordinates: metres, origin at the centre spot, x along the pitch (105 m), y up (68 m).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "Sample_Game_1"
CACHE = ROOT / "data" / "processed" / "game1.npz"

MATCH_ID = "metrica-sample-game-1"
PITCH_X, PITCH_Y = 105.0, 68.0
FPS_RAW, STEP = 25, 5            # keep every 5th frame -> 5 fps
DT = STEP / FPS_RAW              # 0.2 s between kept frames
HIGH_SPEED = 5.5                 # m/s (~19.8 km/h), common high-speed running threshold
MAX_SPEED = 12.0                 # m/s, clip tracking noise
WINDOW_S = 600.0                 # features use the last 10 replay minutes


def _label(team: str, pid: str) -> str:
    return f"{team} {pid.replace('Player', '')}"


def _load_tracking(team: str):
    df = pd.read_csv(RAW / f"Sample_Game_1_RawTrackingData_{team}_Team.csv", skiprows=2)
    df = df.iloc[::STEP].reset_index(drop=True)
    cols = list(df.columns)
    players = [c for c in cols if c.startswith("Player")]
    xy = np.stack([df[[p, cols[cols.index(p) + 1]]].to_numpy(float) for p in players], axis=1)
    ball = df[["Ball", cols[cols.index("Ball") + 1]]].to_numpy(float)
    return df["Time [s]"].to_numpy(float), df["Period"].to_numpy(int), players, xy, ball


def _to_metres(xy: np.ndarray) -> np.ndarray:
    out = np.empty_like(xy)
    out[..., 0] = (xy[..., 0] - 0.5) * PITCH_X
    out[..., 1] = -(xy[..., 1] - 0.5) * PITCH_Y
    return out


def build_cache() -> None:
    t, period, home_ids, home, ball = _load_tracking("Home")
    _, _, away_ids, away, _ = _load_tracking("Away")
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        CACHE, t=t, period=period, home=_to_metres(home), away=_to_metres(away), ball=_to_metres(ball),
        home_ids=np.array(home_ids), away_ids=np.array(away_ids),
    )


@dataclass
class Sub:
    t: float
    team: str
    off: str
    on: str


class Match:
    def __init__(self) -> None:
        if not CACHE.exists():
            if not RAW.exists():
                raise FileNotFoundError("Run `bash scripts/fetch_data.sh` first.")
            build_cache()
        z = np.load(CACHE)
        self.t = z["t"]
        self.period = z["period"]
        self.pos = {"Home": z["home"], "Away": z["away"]}
        self.ball = z["ball"]
        self.ids = {"Home": [str(s) for s in z["home_ids"]], "Away": [str(s) for s in z["away_ids"]]}
        self.duration = float(self.t[-1])
        self.half_time = float(self.t[self.period == 2][0])

        self.in_play = ~np.isnan(self.ball[:, 0])
        # Per-frame speeds (m/s), NaN where the player is off the pitch.
        self.speed = {}
        for team, p in self.pos.items():
            d = np.linalg.norm(np.diff(p, axis=0), axis=2) / DT
            d = np.vstack([np.full((1, p.shape[1]), np.nan), d])
            self.speed[team] = np.clip(d, 0, MAX_SPEED)

        ev = pd.read_csv(RAW / "Sample_Game_1_RawEventsData.csv")
        ev["t_done"] = ev[["Start Time [s]", "End Time [s]"]].max(axis=1)
        for c in ("Start X", "End X"):
            ev[c] = (ev[c] - 0.5) * PITCH_X
        for c in ("Start Y", "End Y"):
            ev[c] = -(ev[c] - 0.5) * PITCH_Y
        self.events = ev.sort_values("t_done").reset_index(drop=True)
        self.subs = self._derive_subs()

    # ---------- helpers ----------
    def _idx(self, t: float) -> int:
        return int(np.clip(np.searchsorted(self.t, t, side="right") - 1, 0, len(self.t) - 1))

    def _derive_subs(self) -> list[Sub]:
        """Substitutions are not in the event file: detect them from players appearing/disappearing."""
        subs = []
        for team in ("Home", "Away"):
            on_pitch = ~np.isnan(self.pos[team][:, :, 0])
            first = {pid: self.t[on_pitch[:, i]].min() for i, pid in enumerate(self.ids[team]) if on_pitch[:, i].any()}
            last = {pid: self.t[on_pitch[:, i]].max() for i, pid in enumerate(self.ids[team]) if on_pitch[:, i].any()}
            ons = sorted((tt, p) for p, tt in first.items() if tt > 1)
            offs = sorted((tt, p) for p, tt in last.items() if tt < self.duration - 1)
            for (t_on, p_on), (t_off, p_off) in zip(ons, offs):
                subs.append(Sub(float(round(t_on, 1)), team, _label(team, p_off), _label(team, p_on)))
        return sorted(subs, key=lambda s: s.t)

    def attacks_right(self, team: str, t: float) -> bool:
        """Does `team` attack towards +x at time t? Teams start each half in their own half."""
        period = 1 if t < self.half_time else 2
        i = int(np.flatnonzero(self.period == period)[0])
        return bool(np.nanmean(self.pos[team][i, :, 0]) < 0)

    # ---------- revealed-at-t views ----------
    def clock(self, t: float) -> dict:
        t = float(np.clip(t, 0, self.duration))
        half = 1 if t < self.half_time else 2
        mins = t / 60 if half == 1 else 45 + (t - self.half_time) / 60
        return {"t": round(t, 1), "period": half, "minute": int(mins), "label": f"{int(mins)}'{int((mins % 1) * 60):02d}", "duration": self.duration}

    def revealed_events(self, t: float) -> pd.DataFrame:
        return self.events[self.events["t_done"] <= t]

    def score(self, t: float) -> dict:
        ev = self.revealed_events(t)
        goals = ev[(ev["Type"] == "SHOT") & ev["Subtype"].fillna("").str.contains("GOAL")]
        return {"Home": int((goals["Team"] == "Home").sum()), "Away": int((goals["Team"] == "Away").sum())}

    def recent_events(self, t: float, n: int = 8) -> list[dict]:
        ev = self.revealed_events(t)
        ev = ev[ev["Type"].isin(["SHOT", "CARD", "SET PIECE", "RECOVERY", "BALL LOST", "FAULT RECEIVED", "CHALLENGE"])].tail(n)
        out = []
        for _, r in ev.iloc[::-1].iterrows():
            out.append({
                "minute": self.clock(r["Start Time [s]"])["label"],
                "team": r["Team"],
                "type": r["Type"],
                "subtype": None if pd.isna(r["Subtype"]) else r["Subtype"],
                "player": _label(r["Team"], r["From"]) if isinstance(r["From"], str) else None,
            })
        return out + [
            {"minute": self.clock(s.t)["label"], "team": s.team, "type": "SUBSTITUTION", "subtype": f"{s.off} off, {s.on} on", "player": s.on}
            for s in self.subs if t - 600 <= s.t <= t
        ]

    def frame(self, t: float) -> dict:
        i = self._idx(t)
        def pts(team):
            return [
                {"id": _label(team, pid), "x": round(float(x), 1), "y": round(float(y), 1)}
                for pid, (x, y) in zip(self.ids[team], self.pos[team][i]) if not np.isnan(x)
            ]
        bx, by = self.ball[i]
        return {"home": pts("Home"), "away": pts("Away"), "ball": None if np.isnan(bx) else {"x": round(float(bx), 1), "y": round(float(by), 1)}}

    def features(self, t: float, window: float = WINDOW_S) -> dict:
        """Transparent indicators from data up to t only."""
        t = float(np.clip(t, 0, self.duration))
        i1 = self._idx(t)
        i0 = self._idx(max(0.0, t - window))
        out = {"window_s": round(min(window, t), 1), "teams": {}}
        ev = self.revealed_events(t)
        ev_w = ev[ev["t_done"] > t - window]
        out["note"] = "Workload is metres per minute of ball-in-play time; drop is versus the player's own earlier rate. A fatigue proxy, not a medical assessment."
        for team in ("Home", "Away"):
            opp = "Away" if team == "Home" else "Home"
            sp = self.speed[team]
            right = self.attacks_right(team, t)
            sign = 1 if right else -1
            in_play = self.in_play
            xy_w = self.pos[team][i0: i1 + 1]
            centroid_y = np.nanmean(xy_w[:, :, 1], axis=1, keepdims=True)
            players = []
            for j, pid in enumerate(self.ids[team]):
                on = ~np.isnan(sp[: i1 + 1, j])
                if not on[i0: i1 + 1].any() or np.isnan(self.pos[team][i1, j, 0]):
                    continue
                first_on = int(np.flatnonzero(on)[0])

                def rate(a, b):
                    w = sp[a:b, j]
                    m = ~np.isnan(w) & in_play[a:b]
                    mins = m.sum() * DT / 60
                    return (float(np.sum(w[m]) * DT / mins) if mins > 1 else float("nan")), w[m]

                minutes_played = (i1 - first_on) * DT / 60
                base_end = i0 if (i0 - first_on) * DT >= 600 else min(first_on + int(900 / DT), i1 + 1)
                base, _ = rate(first_on, base_end)
                recent, w = rate(i0, i1 + 1)
                hsr = float(np.sum(w[w > HIGH_SPEED]) * DT)
                rel_y = np.nanmean(xy_w[:, j, 1] - centroid_y[:, 0]) * sign     # + = team's left
                mean_x = np.nanmean(xy_w[:, j, 0]) * sign                         # + = further forward
                drop = 100 * (1 - recent / base) if base > 0 and minutes_played > 20 and not np.isnan(recent) else 0.0
                players.append({
                    "player": _label(team, pid),
                    "minutes_played": round(minutes_played, 1),
                    "m_per_min_recent": round(recent, 1) if not np.isnan(recent) else None,
                    "m_per_min_baseline": round(base, 1) if not np.isnan(base) else None,
                    "workload_drop_pct": round(float(drop), 1),
                    "high_speed_m_recent": round(hsr, 1),
                    "side": "left" if rel_y > 9 else "right" if rel_y < -9 else "centre",
                    "_x": float(mean_x),
                })
            for p_ in players:
                p_["depth"] = "back" if p_["_x"] < np.nanmedian([q["_x"] for q in players]) - 8 else "front" if p_["_x"] > np.nanmedian([q["_x"] for q in players]) + 8 else "mid"
            gk = min(players, key=lambda p: p["_x"]) if players else None   # GK = deepest player
            for p_ in players:
                p_.pop("_x")
            outfield = [p for p in players if p is not gk]
            xy = xy_w
            ys = np.nanpercentile(xy[:, :, 1], [10, 90], axis=1)
            width = float(np.nanmean(ys[1] - ys[0]))
            xs_sorted = np.sort(xy[:, :, 0] * sign, axis=1)
            line_height = float(np.nanmean(xs_sorted[:, 1]) + PITCH_X / 2)  # 2nd-deepest = back line, from own goal

            # Opponent entries into this team's defensive third, by channel (team's left / centre / right).
            o = ev_w[(ev_w["Team"] == opp) & ev_w["Type"].isin(["PASS", "SHOT", "BALL LOST"])]
            ox = o["End X"] * (-sign)   # opponent attacking towards this team's goal => positive near our goal
            oy = o["End Y"] * sign
            ey = oy[ox > PITCH_X / 6]
            entries = {"left": int((ey > 11).sum()), "centre": int(((ey >= -11) & (ey <= 11)).sum()), "right": int((ey < -11).sum())}
            passes = int(((ev_w["Team"] == team) & (ev_w["Type"] == "PASS")).sum())
            out["teams"][team] = {
                "attacking": "right" if right else "left",
                "width_m": round(width, 1),
                "defensive_line_m_from_goal": round(line_height, 1),
                "passes_in_window": passes,
                "opponent_final_third_entries": entries,
                "shots_so_far": int(((ev["Team"] == team) & (ev["Type"] == "SHOT")).sum()),
                "most_tired": sorted(outfield, key=lambda p: -p["workload_drop_pct"])[:3],
                "players": outfield,
            }
        minutes = max(t / 60, 1.0)
        out["shot_rate_per_min"] = {tm: round(out["teams"][tm]["shots_so_far"] / minutes, 3) for tm in ("Home", "Away")}
        return out

    # ---------- resolution (only call once replay t >= deadline) ----------
    def shots_between(self, t0: float, t1: float) -> pd.DataFrame:
        ev = self.events
        return ev[(ev["Type"] == "SHOT") & (ev["Start Time [s]"] > t0) & (ev["Start Time [s]"] <= t1)]

    def passes_between(self, t0: float, t1: float) -> dict:
        ev = self.events
        p = ev[(ev["Type"] == "PASS") & (ev["Start Time [s]"] > t0) & (ev["Start Time [s]"] <= t1)]
        return {"Home": int((p["Team"] == "Home").sum()), "Away": int((p["Team"] == "Away").sum())}

    def subs_after(self, t0: float, team: str) -> list[Sub]:
        return [s for s in self.subs if s.team == team and s.t > t0]


@lru_cache(maxsize=1)
def get_match() -> Match:
    return Match()


if __name__ == "__main__" and os.getenv("VIEW_BUILD_CACHE", "1") == "1":
    build_cache()
    m = get_match()
    print("duration", m.duration, "half", m.half_time, "subs", m.subs)
    import json
    f = m.features(1800)
    print(json.dumps({k: v for k, v in f["teams"]["Home"].items() if k != "players"}, indent=1))
    print(m.score(1800), m.recent_events(1800)[:3])


def _shot_line(r, player: str, score: dict) -> str:
    sub = str(r["Subtype"]) if isinstance(r["Subtype"], str) else ""
    head = "HEAD" in sub
    if "GOAL" in sub:
        how = "heads it in" if head else "finds the net"
        return f"Goal! {player} {how}. {score['Home']}–{score['Away']}."
    if "WOODWORK" in sub:
        return f"{player} hits the woodwork{' with a header' if head else ''}!"
    if "SAVED" in sub:
        return f"{'Header' if head else 'Shot'} from {player}, and the keeper saves."
    if "BLOCKED" in sub:
        return f"{player} shoots, blocked."
    return f"{player} {'heads' if head else 'shoots'} wide."


def key_moments(m: "Match", t: float, n: int = 25) -> list[dict]:
    """Commentary lines for every key moment revealed by replay time t, newest first."""
    ev = m.revealed_events(t)
    out = []
    for idx, r in ev[ev["Type"].isin(["SHOT", "CARD"])].iterrows():
        tt = float(r["Start Time [s]"])
        player = _label(r["Team"], r["From"]) if isinstance(r["From"], str) else r["Team"]
        if r["Type"] == "SHOT":
            sub = str(r["Subtype"]) if isinstance(r["Subtype"], str) else ""
            text = _shot_line(r, player, m.score(float(r["t_done"])))
            kind = "goal" if "GOAL" in sub else "shot"
        else:
            text, kind = f"Yellow card for {player}.", "card"
        out.append({"id": f"e{idx}", "t": tt, "minute": m.clock(tt)["label"], "team": r["Team"], "kind": kind, "text": text})
    for i, s in enumerate(m.subs):
        if s.t <= t:
            out.append({"id": f"s{i}", "t": s.t, "minute": m.clock(s.t)["label"], "team": s.team, "kind": "sub",
                        "text": f"Change for {s.team}: {s.on} comes on, {s.off} goes off."})
    if t >= m.half_time:
        out.append({"id": "ht", "t": m.half_time, "minute": "45'00", "team": None, "kind": "period", "text": "Second half under way."})
    out.append({"id": "ko", "t": 0.0, "minute": "0'00", "team": None, "kind": "period", "text": "Kick off. Home against Away."})
    if t >= m.duration:
        sc = m.score(t)
        out.append({"id": "ft", "t": m.duration, "minute": m.clock(m.duration)["label"], "team": None, "kind": "period",
                    "text": f"Full time. Home {sc['Home']}, Away {sc['Away']}."})
    # Workload check every 10 minutes from 20', from data revealed at that moment.
    for mark in range(1200, int(min(t, m.duration)) + 1, 600):
        f = m.features(float(mark))
        tired = f["teams"]["Home"]["most_tired"][:1]
        if tired and tired[0]["workload_drop_pct"] >= 15:
            p = tired[0]
            out.append({"id": f"w{mark}", "t": float(mark), "minute": m.clock(mark)["label"], "team": "Home", "kind": "insight",
                        "text": f"Workload check: {p['player']} is running {round(p['workload_drop_pct'])}% less than earlier. An estimate, not an injury."})
    out.sort(key=lambda x: -x["t"])
    return out[:n]
