"""Read public wiki tables. No player files or search terms are sent."""
import json
import math
import os
import re
import time
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.request import Request, urlopen

from . import APP_VERSION

CACHE = Path(os.getenv("LOCALAPPDATA",Path.home())) / "TBH_Auto" / "wiki"
BASE = "https://taskbarhero.wiki"
MODES = {"NORMAL":"Thường", "NIGHTMARE":"Ác mộng", "HELL":"Địa ngục", "TORMENT":"Torment"}
KINDS = {"DECORATION":"Trang trí","ENGRAVING":"Khắc","INSCRIPTION":"Khắc chữ",
         "CRAFTING":"Chế tạo","OFFERING":"Hiến tế","SOULSTONE":"Đá linh hồn"}


def fetch(path):
    req = Request(BASE + path, headers={"User-Agent":f"TBH-Auto/{APP_VERSION} (Windows; +https://github.com/crowjay1807/TBH-Auto)"})
    with urlopen(req,timeout=15) as res:
        data = res.read(12_000_001)
        if len(data)>12_000_000:
            raise ValueError("Dữ liệu quá lớn")
        return data


def cached(name, loader, ttl=86400):
    file = CACHE / name
    try:
        if time.time()-file.stat().st_mtime < ttl:
            return file.read_bytes()
    except OSError:
        pass
    try:
        data = loader()
    except (OSError, ValueError):
        if file.exists():
            return file.read_bytes()
        raise
    try:
        CACHE.mkdir(exist_ok=True, parents=True)
        tmp = file.with_suffix(f".{os.getpid()}.part")
        tmp.write_bytes(data)
        tmp.replace(file)
    except OSError:
        pass
    return data


def table(name):
    def load():
        data = fetch("/data/"+name+".json")
        json.loads(data)
        return data
    return json.loads(cached(name.replace("/","_")+".json",load))


def icon(path):
    if not re.fullmatch(r"/game/(?:items/materials|skills|runes)/[\w-]+\.png",path or ""):
        return None
    def load():
        data=fetch(path)
        if not data.startswith(b"\x89PNG") or len(data)>500_000:
            raise ValueError("Icon không hợp lệ")
        return data
    return cached(path.split("/")[-1],load,30*86400)


def vi(d):
    d=d or {}
    return d.get("vi-VN") or d.get("en-US") or "—"


def plain(s):
    return "".join(c for c in unicodedata.normalize("NFD",s.lower().replace("đ","d"))
                   if not unicodedata.combining(c))


def stage_order(r):
    return (list(MODES).index(r["difficulty"]),r["act"],r["stageNo"],r["key"])


def stage_name(r):
    return f'{MODES[r["difficulty"]]} {r["label"]}'


def seconds(s):
    parts = s.strip().replace(",",".").split(":")
    if len(parts)>2 or (len(parts)==2 and (not parts[0].isdigit() or not 0<=float(parts[1])<60)):
        raise ValueError
    v = float(parts[-1]) + (60*int(parts[0]) if len(parts)==2 else 0)
    if not 0<v<=86400:
        raise ValueError
    return v


def level_factor(hero, stage):
    if not hero:
        return 1
    scale = 1 + math.log1p(hero)/10
    over = hero>=stage
    floor = .5 if over else .4
    distance = abs(hero-stage) - int(scale*(2 if over else 5))
    width = int(scale*(5 if over else 6))
    if distance<=0:
        return 1
    if distance<=width:
        return 1-(1-floor)*(distance/width)**2
    return max(.01,floor*(.01/floor)**((distance-width)/max(1,hero/3)))


def optimize(stages, times, ceiling, hero, bonus, gold):
    import numpy as np
    samples = [r for r in stages if r["key"] in times]
    x = np.array([(r["totalHP"],r["waves"]) for r in samples],float)
    y = np.array([times[r["key"]] for r in samples])
    if len(samples)<2:
        raise ValueError
    (hp,wave),_,rank,_ = np.linalg.lstsq(x,y,rcond=None)
    if wave<0:
        wave = 0
        hp = np.dot(x[:,0],y)/np.dot(x[:,0],x[:,0])
    if rank<2 or hp<=0:
        raise ValueError
    out=[]
    for r in stages:
        if stage_order(r)>stage_order(ceiling):
            continue
        sec = times.get(r["key"],hp*r["totalHP"]+wave*r["waves"])
        exp = r["expectedEXP"]*level_factor(hero,r["level"])*(1+bonus/100)
        out.append((r,sec,exp*3600/sec,r["expectedGold"]*3600/sec))
    return sorted(out,key=lambda v:v[3 if gold else 2],reverse=True),1/hp,wave


def materials():
    kinds={r["ItemKey"]:r["MATERIALTYPE"] for r in table("t/materials")}
    grades=[g["GRADE"] for g in table("grades")]
    items=[dict(r,kind=kinds[r["id"]]) for r in table("items") if r["id"] in kinds]
    for item in items:
        if not item["name"]:
            item["name"]={"vi-VN":f'{KINDS[item["kind"]]} #{item["id"]}'}
    return sorted(items,key=lambda r:(list(KINDS).index(r["kind"]),grades.index(r["grade"]),r["id"]))


def sources():
    groups=defaultdict(set)
    for r in table("t/item_groups"):
        groups[r["ItemGroupKey"]].add(r["ItemKey"])
    drops=defaultdict(set)
    for r in table("t/drops"):
        if r["Weight"] and r["Weight"]>0:
            key=r["RewardKey"]
            drops[r["DropKey"]].update(groups[key] if r["REWARDTYPE"]=="ITEMGROUP" else [key])
    detail=table("items_detail")
    result=defaultdict(set)
    for r in table("t/stages"):
        label=f'{MODES[r["STAGEDIFFICULITY"]]} {r["Act"]}-{r["StageNo"]}'
        def record(item,source):
            if item:
                result[item].add((label,source))
                for child in drops[detail.get(str(item),{}).get("dropKey")]:
                    result[child].add((label,source))
        for kind,title in (("Monster","Rương quái"),("Boss","Rương boss")):
            if r[kind+"DropItemRate"]:
                record(r[kind+"DropItemKey"],title)
        for item in drops[r["FirstClearDropKey"]]:
            record(item,"Lần đầu")
        record(r["SoulstoneItemKey"],"Đá linh hồn")
    for row in table("t/synthesis_drops"):
        if row["ItemSynthesisType"]=="Material":
            for item in drops[row["DropKey"]]:
                result[item].add(("Tổng hợp",f'Bậc {row["RecipeTier"]}'))
    return result


def latest_save():
    folder=Path.home()/"AppData/LocalLow/TesseractStudio/TaskbarHero"
    live=folder/"SaveFile_Live.es3"
    files=[live,*folder.glob("SaveFile_Live_*.es3.bak"),*folder.glob("Live_daily_*.es3"),
           *folder.glob("SaveFile_Live_backup_*.es3")]
    choices=[(p.stat().st_mtime_ns,p==live,p) for p in files if p.is_file() and p.stat().st_size]
    if not choices:
        return "Không thấy SaveFile_Live.es3 trong thư mục game."
    stamp,_,file=max(choices)
    with file.open("rb") as stream:
        header=stream.read(32)
    if not header or file.stat().st_mtime_ns!=stamp:
        return "Game đang ghi save. Hãy mở lại Build."
    date=time.strftime("%d/%m %H:%M:%S",time.localtime(stamp/1e9))
    return f"{file.name}  ·  {date}  ·  Chưa đọc được đội hình từ ES3."


VARIANTS = {"Cơ bản":"base","Hunter":"hunter","Slayer":"slayer","Cả hai":"both"}
PASSIVE_ICONS = {
    "ElementalDodgeChance":"DodgeChance", "IncreaseAreaOfEffectDamage":"AreaOfEffectDamage",
    "IncreaseProjectileDamage":"ProjectileDamage", "SkillDurationIncrease":"Duration",
    "SkillHealIncrease":"SkillHealAmount",
}


def source_table(item_id):
    if not table("sources/_index").get(str(item_id)):
        return []
    return table(f"sources/{int(item_id)}")


def drop_rates(entries,variant):
    """Key by map and chest type. Percentages are per roll, not per clear."""
    result={}
    for entry in entries:
        source={"boss":"Rương boss","monster":"Rương quái"}.get(entry.get("via"))
        if not source:
            continue
        chance=entry.get("pct")
        if isinstance(chance,dict):
            chance=chance.get(variant)
        if not isinstance(chance,(float,int)) or not 0<=chance<=100:
            continue
        for stage in entry.get("stages",[]):
            rate=stage.get("rate")
            if not isinstance(rate,(float,int)) or not 0<=rate<=1000:
                continue
            label=f'{MODES[stage["diff"]]} {stage["act"]}-{stage["no"]}'
            result[label,source]=(rate/10,chance,rate*chance/1000)
    return result


def builds():
    heroes=table("heroes")
    skills={s["SkillKey"]:s for s in table("skills")}
    passives={s["PassiveSkillKey"]:s for s in table("passive_skills")}
    runes=table("runes")
    info={}
    for h in heroes:
        rows=[]
        for attr in h["attributes"]:
            if "activeSkill" in attr:
                sk=skills[attr["activeSkill"]["key"]]
                rows.append(("Chủ động",vi(sk["SkillNameKey_i18n"]),attr["maxLevel"],
                             sk.get("icon") or f'/game/skills/Skill_{sk["SkillKey"]}.png'))
            elif attr["key"] in passives:
                sk=passives[attr["key"]]
                stat=sk["STATTYPE"]
                path=sk.get("icon") or f'/game/skills/Passive_{PASSIVE_ICONS.get(stat,stat)}.png'
                rows.append(("Bị động",vi(sk["SkillNameKey_i18n"]),attr["maxLevel"],path))
        info[vi(h["HeroNameKey_i18n"])]=(h,rows)
    return info,[("Rune",vi(r["NameKey_i18n"]),r["MaxLevel"],r["icon"]) for r in runes]
