"""Local per-machine, per-build round measurements."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import NamedTuple


class Reading(NamedTuple):
    level: int
    exp: int
    cap: int
    gold: int


def gains(before, after):
    if before is None or after is None:
        return None, None
    xp = None
    if before.level == after.level and before.cap == after.cap and after.exp >= before.exp:
        xp = after.exp - before.exp
    elif after.level == before.level + 1:
        xp = before.cap - before.exp + after.exp
    return xp, after.gold - before.gold


class Dataset:
    def __init__(self, path=None):
        self.path = path or Path(os.getenv("LOCALAPPDATA", Path.home())) / "TBH_Auto" / "dataset" / "rounds.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rounds (
                id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
                profile TEXT, map TEXT, seconds REAL, exp INTEGER, gold INTEGER,
                start_level INTEGER, start_exp INTEGER, start_cap INTEGER, start_gold INTEGER,
                end_level INTEGER, end_exp INTEGER, end_cap INTEGER, end_gold INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
                profile TEXT, map TEXT, event TEXT, seconds REAL,
                level INTEGER, exp INTEGER, cap INTEGER, gold INTEGER,
                exp_min REAL, gold_min REAL)""")
            db.execute("CREATE INDEX IF NOT EXISTS profile_map ON rounds(profile,map)")
            db.commit()

    def sample(self, profile, label, event, seconds, reading, rates):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""INSERT INTO samples(profile,map,event,seconds,level,exp,cap,gold,exp_min,gold_min)
                          VALUES(?,?,?,?,?,?,?,?,?,?)""",
                       (profile,label,event,seconds,*reading,*rates))
            db.commit()

    def save(self, profile, label, seconds, before, after):
        xp, gold = gains(before, after)
        empty = (None,) * 4
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""INSERT INTO rounds(profile,map,seconds,exp,gold,
                start_level,start_exp,start_cap,start_gold,end_level,end_exp,end_cap,end_gold)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (profile, label, seconds, xp, gold, *(before or empty), *(after or empty)))
            db.commit()

    def report(self, profile):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("""SELECT map, count(*), count(exp), count(gold), avg(seconds),
                avg(exp), avg(gold),
                60.0*sum(exp)/sum(CASE WHEN exp IS NOT NULL THEN seconds END),
                60.0*sum(gold)/sum(CASE WHEN gold IS NOT NULL THEN seconds END)
                FROM rounds WHERE profile=? GROUP BY map ORDER BY 8 DESC""", (profile,)).fetchall()

    def latest(self, profile, label=None):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("""SELECT map,seconds,exp,gold FROM rounds WHERE profile=?
                AND (? IS NULL OR map=?) ORDER BY id DESC LIMIT 1""", (profile,label,label)).fetchone()

    def history(self, profile):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("""SELECT datetime(at,'localtime'),map,seconds,exp,gold,
                start_level,start_exp,start_cap,start_gold,end_level,end_exp,end_cap,end_gold
                FROM rounds WHERE profile=? ORDER BY id DESC""",(profile,)).fetchall()
