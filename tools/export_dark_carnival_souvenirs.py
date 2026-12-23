"""导出《暗黑狂欢 · 迷乱奇境》的纪念品（relic / souvenir）清单，按英雄归类。

用法：python tools/export_dark_carnival_souvenirs.py [--out 目录]
默认写到 data/dark_carnival/（data/ 不进 git），生成 souvenirs.csv 和 souvenirs.json。

数据来源（本机 Dota 安装目录，只读游戏文件）：
  game/dota_addons/dark_carnival/scripts/npc/npc_items_relics.txt      纪念品定义
  game/dota_addons/dark_carnival/resource/addon_english.txt / addon_schinese.txt   名字、描述
  game/dota/pak01_dir.vpk 里的 resource/localization/abilities_*.txt   技能名（给描述认技能用）

归类办法：纪念品文件里没有「归属英雄」字段，只能从描述反推——把描述里出现的
技能名（中英文，且该技能名只对应一个英雄才算）和英雄名换算成英雄投票，
得票最多的英雄就是这件纪念品的主人；一条都没命中的记为「通用」。

注意：这是启发式归类。模式真正的商店 / 掉落过滤在编译后的模式代码里，
这里只能给出「效果绑定的是谁的技能」。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from dota_assistant.core import dota_install  # noqa: E402
from dota_assistant.core.vpk import VPK  # noqa: E402

RELIC_PREFIX = "item_dark_carnival_relic_"
AB_PREFIX = "dota_tooltip_ability_"
NAME_WEIGHT = 3  # 描述里直接点名英雄，权重比技能名高
AB_WEIGHT = 1


def read_kv(path: Path) -> dict[str, str]:
    """读 Valve 的 "键" "值" 文本（够了，不处理多行值）。"""
    out: dict[str, str] = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line.startswith('"'):
                continue
            m = re.match(r'^"(.*?)"\s+"(.*)"$', line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def relic_blocks(path: Path) -> list[str]:
    """纪念品文件里所有 item_dark_carnival_relic_* 的键名。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        return re.findall(r'\n\t"(' + RELIC_PREFIX + r'[A-Za-z0-9_]+)"\s*\{', f.read())


def relic_cost(path: Path, key: str) -> str:
    """从物品块里抠 ItemCost（没有就空）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r'\n\t"' + re.escape(key) + r'"\s*\{(.*?)\n\t\}', text, re.S)
    if not m:
        return ""
    c = re.search(r'"ItemCost"\s+"(-?\d+)"', m.group(1))
    return c.group(1) if c else ""


def ability_names(text: str) -> dict[str, str]:
    """技能键 -> 显示名（只取名字条目，丢掉 Description / Note / 数值标签一类）。"""
    out: dict[str, str] = {}
    skip = ("_description", "_note", "_lore", "_scepter", "_shard", "_ad_", "_alt")
    for line in text.splitlines():
        m = re.match(r'^"(.*?)"\s+"(.*)"$', line.strip())
        if not m:
            continue
        low = m.group(1).lower()
        if not low.startswith(AB_PREFIX):
            continue
        ability = low[len(AB_PREFIX):]
        if any(s in ability for s in skip):
            continue
        out[ability] = m.group(2)
    return out


def hero_of_ability(ability: str, hero_keys: set[str]) -> str | None:
    best: str | None = None
    for hk in hero_keys:
        if ability.startswith(hk + "_") and (best is None or len(hk) > len(best)):
            best = hk
    return best


def build_ability_index(names: dict[str, str], hero_keys: set[str]) -> dict[str, str]:
    """技能显示名 -> 英雄键；同一个名字对应多个英雄的丢掉（避免 "Spirit" 这种误判）。"""
    seen: dict[str, set[str]] = {}
    for ability, display in names.items():
        if not display or "%" in display or "<" in display or "{" in display:
            continue
        if len(display) < 4:
            continue
        hero = hero_of_ability(ability, hero_keys)
        if hero:
            seen.setdefault(display.strip().lower(), set()).add(hero)
    return {name: next(iter(hs)) for name, hs in seen.items() if len(hs) == 1}


def mentions(text: str, name: str) -> bool:
    """描述里是否出现这个名字。中文直接找子串，英文按整词找（否则 "Io" 会命中 duration / confusion）。"""
    if not name:
        return False
    if name.isascii():
        return re.search(r"\b" + re.escape(name.lower()) + r"\b", text.lower()) is not None
    return name in text


def classify(
    text: str,
    ability_index: dict[str, str],
    hero_names: dict[str, str],
) -> tuple[str, list[str]]:
    """给一段描述投票，返回 (英雄键, 命中的技能名)。认不出就返回 ('', [])。"""
    votes: dict[str, int] = {}
    hits: list[str] = []
    for name, hero in ability_index.items():
        if mentions(text, name):
            votes[hero] = votes.get(hero, 0) + AB_WEIGHT
            hits.append(name)
    for alias, hero in hero_names.items():
        if mentions(text, alias):
            votes[hero] = votes.get(hero, 0) + NAME_WEIGHT
    if not votes:
        return "", hits
    return max(votes.items(), key=lambda kv: kv[1])[0], hits


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=REPO / "data" / "dark_carnival", help="输出目录")
    args = ap.parse_args(argv)

    dota = dota_install.find_dota()
    if dota is None:
        print("找不到 Dota 安装目录（config.toml 或 Steam 库）", file=sys.stderr)
        return 1
    addon = Path(dota) / "game" / "dota_addons" / "dark_carnival"
    relic_file = addon / "scripts" / "npc" / "npc_items_relics.txt"
    if not relic_file.exists():
        print(f"游戏目录里没有这个模式的文件：{relic_file}", file=sys.stderr)
        return 1

    heroes = json.loads((REPO / "data" / "heroes.json").read_text(encoding="utf-8"))
    hero_cn = {h["key"]: h["name_cn"] for h in heroes}
    hero_keys = set(hero_cn)
    # 描述里可能直接点英雄的名字（中英文）
    hero_alias: dict[str, str] = {}
    for h in heroes:
        hero_alias[h["name_en"]] = h["key"]
        if len(h["name_cn"]) >= 2:
            hero_alias[h["name_cn"]] = h["key"]

    # 技能名索引（英文 + 中文）
    pak = Path(dota) / "game" / "dota" / "pak01_dir.vpk"
    vpk = VPK(pak)
    ability_index: dict[str, str] = {}
    for lang in ("english", "schinese"):
        text = vpk.read(f"resource/localization/abilities_{lang}.txt").decode("utf-8", errors="replace")
        ability_index.update(build_ability_index(ability_names(text), hero_keys))

    en = read_kv(addon / "resource" / "addon_english.txt")
    cn = read_kv(addon / "resource" / "addon_schinese.txt")

    rows: list[dict[str, str]] = []
    for key in relic_blocks(relic_file):
        short = key[len(RELIC_PREFIX):]
        name_cn = cn.get("DOTA_Tooltip_Ability_" + key, "") or cn.get("DOTA_Tooltip_ability_" + key, "")
        name_en = en.get("DOTA_Tooltip_Ability_" + key, "") or en.get("DOTA_Tooltip_ability_" + key, "")
        desc_cn = cn.get("DOTA_Tooltip_ability_" + key + "_Description", "")
        desc_en = en.get("DOTA_Tooltip_ability_" + key + "_Description", "")
        hero, hits = classify(" ".join((desc_cn, desc_en)), ability_index, hero_alias)
        rows.append({
            "英雄": hero_cn.get(hero, "通用"),
            "英雄键": hero,
            "纪念品(中文)": name_cn,
            "纪念品(英文)": name_en,
            "物品键": key,
            "价格": relic_cost(relic_file, key),
            "依据": "; ".join(hits),
            "描述": desc_cn or desc_en,
            "描述(英文)": desc_en if desc_cn else "",
        })

    rows.sort(key=lambda r: (r["英雄"] == "通用", r["英雄"], r["纪念品(中文)"] or r["纪念品(英文)"]))
    args.out.mkdir(parents=True, exist_ok=True)
    csv_path = args.out / "souvenirs.csv"
    json_path = args.out / "souvenirs.json"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [])
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"模式": "dark_carnival / 迷乱奇境", "条数": len(rows), "纪念品": rows},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    named = [r for r in rows if r["英雄键"]]
    print(f"纪念品 {len(rows)} 件：认出英雄 {len(named)} 件，通用 {len(rows) - len(named)} 件")
    print(f"写入 {csv_path}")
    print(f"写入 {json_path}")
    inv = [r["纪念品(中文)"] for r in rows if r["英雄键"] == "invoker"]
    print(f"卡尔：{len(inv)} 件 —— {'、'.join(inv)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
