"""一键启动：双击「启动助手.bat」走这里。能自动做的准备工作都自动做，只在缺东西时问一句。

  0. 上次更新助手留下的 _update/ 删掉（upgrade.py）
  1. 没有 config.toml → 从 config.example.toml 生成；好友代码、token、AI 来源在控制面板「设置」里填（第一次会自动弹出）
  2. 没装 Electron 界面 → 有 Node.js 就自动 npm install；没有就提示去装（打包版自带，不用装）
  3. 找到 Dota 安装目录 → 自动写 GSI 配置（第一次会提醒加启动项 -gamestateintegration）
  4. 数据过期 → 自动更新（全量 3 天一次；出了新大版本马上更新，上线头 days 天一天一次；个人数据半天一次）；
     知识库每次启动看一眼，字母小版本（7.42a）也马上换
  5. 启动助手
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import time
from pathlib import Path

from . import update, upgrade
from ..core import config
from ..core.config import DATA_DIR, ROOT
from ..sources import assets, http, player
from ..sources import stats as stats_mod

FULL_UPDATE_DAYS = 3
PATCH_EARLY_UPDATE_HOURS = 24   # 新版本上线不满 days 天：数据只有上线以后的局，一天一更
PLAYER_UPDATE_HOURS = 12
FIRST_RUN_MARK = DATA_DIR / ".gsi_hint_shown"
log = logging.getLogger(__name__)


def _say(msg: str) -> None:
    """给玩家看的提示：打印到窗口，同时记进日志"""
    print(msg, flush=True)
    log.info(msg.strip())


def ensure_config() -> config.Config:
    path = ROOT / "config.toml"
    if not path.exists():
        config.save({}, path)
        _say(f"已生成 {path.name}。好友代码、STRATZ token、AI 打法用哪家，在控制面板右上角「设置」里填\n")
    return config.load()


def ensure_electron() -> bool:
    from .webui import ELECTRON_DIR, find_electron
    if find_electron():
        return True
    if config.FROZEN:
        _say("界面文件不全（ui 文件夹缺了），重新解压一次完整的压缩包。")
        return False
    npm = shutil.which("npm")
    if not npm:
        _say("界面需要 Node.js：到 https://nodejs.org 下载 LTS 版安装，装完重新双击「启动助手」。")
        return False
    _say("第一次使用，安装界面组件（Electron，约 1~3 分钟）…")
    r = subprocess.run([npm, "install", "--no-fund", "--no-audit"], cwd=ELECTRON_DIR)
    log.info("npm install 返回 %s", r.returncode)
    if r.returncode == 0 and not find_electron() and shutil.which("node"):
        # 实测 npm 11 装完有时没下载 Electron 本体（安装脚本没跑），手动补跑一次
        subprocess.run([shutil.which("node"), "node_modules/electron/install.js"], cwd=ELECTRON_DIR)
    if r.returncode != 0 or not find_electron():
        _say("界面组件安装失败，看上面的报错；网络不好可以多试一次。")
        return False
    return True


def ensure_gsi(cfg: config.Config) -> None:
    from ..core.dota_install import find_dota
    from ..game.gsi import ensure_cfg
    dota = find_dota(cfg.dota_dir)
    if dota is None:
        _say("没找到 Dota 2 安装目录（要有 game\\dota\\pak01_dir.vpk），GSI 没法自动配：\n"
             "  控制面板右上角「设置」里填 Dota 目录（Steam 里右键 Dota 2 → 管理 → 浏览本地文件 就是它）；\n"
             "  填好之前阵营要在控制面板手动选。")
        return
    log.info("Dota 目录：%s", dota)
    written = ensure_cfg(dota, cfg.gsi_port)
    if written:
        _say(f"已写入 GSI 配置：{written}（Dota 开着的话要重开才生效）")
    if not FIRST_RUN_MARK.exists():
        _say("提醒（只说一次）：Steam 库里右键 Dota 2 → 属性 → 启动选项，加上  -gamestateintegration\n"
              "              Dota 设置：显示模式改「无边框窗口」，社交里打开「公开比赛数据」。\n")
        DATA_DIR.mkdir(exist_ok=True)
        FIRST_RUN_MARK.write_text("1", encoding="utf-8")


def ensure_grid_portraits(cfg: config.Config) -> None:
    """选人网格认禁用要用游戏自己的英雄图（gamefiles.py）；游戏更新了才重新导出"""
    from ..vision import gamefiles
    from ..core.dota_install import find_dota
    dota = find_dota(cfg.dota_dir)
    heroes_file = DATA_DIR / "heroes.json"
    if dota is None or not heroes_file.exists():
        return
    try:
        n, missing = gamefiles.extract_selection(dota, json.loads(heroes_file.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        log.warning("网格图导出失败，禁用识别用不了：%s", e)
        return
    if n:
        _say(f"已从游戏资源导出 {n} 张选人网格图（识别禁用用）" + (f"，没取到：{', '.join(missing)}" if missing else ""))


def _age_hours(p: Path) -> float:
    return (time.time() - p.stat().st_mtime) / 3600 if p.exists() else float("inf")


def full_update_reason(cfg: config.Config, patch_start=stats_mod.patch_start) -> str | None:
    """要不要全量更新、为什么（None = 不用）。玩家 2026-11-19 定推荐只用当前版本的数据：
    除了 3 天一次，克制数据是新版本上线前拉的就马上更新；上线不满 days 天（只统计了上线以后的局，局数涨得快）一天一更"""
    stats = stats_mod.stats_path(cfg)
    if not stats.exists() or not stats.with_name("heroes.json").exists():    # 都在 data/ 下
        return "第一次用，下载数据"
    if _age_hours(stats) > FULL_UPDATE_DAYS * 24:
        return "数据 3 天一更"
    try:
        s = json.loads(stats.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "克制数据文件读不了，重新下载"
    if s.get("since") and _age_hours(stats) > PATCH_EARLY_UPDATE_HOURS:
        return f"{s.get('patch')} 刚上线，数据一天一更"
    patch = patch_start(log=lambda m: log.info(m.strip()))   # 联网问一下当前版本，拉不到就不按版本判断
    if patch and s.get("fetched_at", stats.stat().st_mtime) < patch[1]:
        return f"{patch[0]} 上线了，换成新版本的数据"
    return None


def new_hero_reason() -> str | None:
    """版本号没变也可能出新英雄，发现后连同位置、克制和配合一起刷新。"""
    try:
        known = assets.load_heroes().by_id
        new = [h["localized_name"] for h in assets.fetch_hero_stats() if h["id"] not in known]
    except (*http.NETWORK_ERRORS, OSError, KeyError, ValueError, TypeError) as e:
        log.info("新英雄检查失败：%s", e)
        return None
    return f"有新英雄：{'、'.join(new)}" if new else None


def ensure_kb(current_patch=None) -> bool:
    """知识库跟上 Valve 当前版本，**含字母小版本**：玩家 2026-11-25 定 7.42a 这种小版本不切胜率数据（full_update_reason
    不会因为它全量更新），但技能 / 物品数值变了，知识库（机制说明、AI 打法资料、大招冷却）得马上换。
    每台电脑启动时各自查一次（打包版自带的、游戏电脑上的都靠这个跟上），一个请求；返回是否更新了"""
    from .. import kb
    cur = (current_patch or kb.current_patch)()
    old, known = kb.local_status()
    ids = list(assets.load_heroes().by_id)
    if old == cur and known.issuperset(ids):
        return False
    if old != cur:
        _say(f"知识库更新到 {cur}{f'（本机是 {old}）' if old else ''}，约 1~2 分钟 …")
    kb.update(ids, log=lambda m: log.info(m.strip()), force=old != cur)
    update.fetch_icons(log=lambda m: log.info(m.strip()))     # 对面大招图标跟着知识库挑
    return True


def ensure_data(cfg: config.Config) -> None:
    stats = stats_mod.stats_path(cfg)
    try:
        reason = full_update_reason(cfg) or new_hero_reason()
        if reason:
            _say(f"更新数据（{reason}，约 5 分钟）…")
            update.update(cfg)                   # 里面已经带知识库
        else:
            try:
                ensure_kb()
            except Exception as e:               # 知识库没跟上不影响选人推荐，用旧的照样开
                log.info("知识库更新失败的详细信息", exc_info=True)
                print(f"知识库没更新上（{e}），先用旧的。")
            if ((cfg.account_id and _age_hours(player.PLAYER_FILE) > PLAYER_UPDATE_HOURS)
                    or player.needs_update(cfg)):
                player.update_player(cfg)
        if not assets.ITEM_ICON_DIR.exists():      # 装备图标是 2026-10-26 加的：老数据不用等全量更新
            assets.fetch_item_icons()
        if not assets.ICONS_DONE.exists():         # 顶栏图标 2026-10-27 起预下：老数据第一次启动补一遍
            update.fetch_icons()
    except Exception as e:                       # 没网时用旧数据照样能开
        if not stats.exists():
            raise
        log.info("数据更新失败的详细信息", exc_info=True)
        print(f"数据更新失败（{e}），先用旧数据。")


def no_key_note(cfg: config.Config) -> str:
    """没填 STRATZ token / 调不了 AI 时，启动窗口里说一句哪些照常、少了哪些（不填也能用，只是提醒）"""
    from ..ai import llm
    out = []
    if not cfg.stratz_token:
        out.append("没填 STRATZ token：选人推荐、机制提醒、出装针对装、各种计时照常用；"
                   "少了对线胜负、起手装、强势期、同分段出装节奏")
        src = stats_mod.positions_source(cfg)
        if src == "opendota":
            out.append("  分位置数据是用 OpenDota 分路凑的，猜位置比 STRATZ 的准确度低一些")
        elif src is None:
            out.append("  也没有分位置数据：推荐只能按定位标签粗筛位置，对面分路猜不了")
    reason = llm.unavailable(cfg) if cfg.ai_plan else ""
    if reason:
        out.append(f"AI 打法用不了（{reason}），其余功能不受影响")
    if out:
        out.append("要补上就在控制面板右上角「设置」里填\n")
    return "\n".join(out)


def main() -> int:
    upgrade.cleanup()                            # 上次更新留下的下载 / 旧文件
    cfg = ensure_config()
    if not ensure_electron():
        return 1
    ensure_gsi(cfg)
    ensure_data(cfg)
    ensure_grid_portraits(cfg)
    note = no_key_note(cfg)
    if note:
        _say(note)
    _say("启动助手…（关掉控制面板窗口即退出）")
    from .webui import run
    return run(cfg)
