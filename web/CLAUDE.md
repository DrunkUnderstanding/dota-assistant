[根目录](../CLAUDE.md) > **web**

# web：界面页面

## 职责

界面全部是原生 HTML / CSS / JS（ES module），**不用前端框架、不打包**，改完刷新页面就生效（HANDOFF 第 12 节）。页面由 `app/webui.py` 的本机服务提供，Electron（`electron/main.js`）开窗口加载；状态以 Python 那边为准，页面只负责「把快照画出来、把操作发回去」，不存局面。

控制面板和查询页参考 OpenCode 桌面端，用中性炭灰、细分隔线和线性图标。阵营和正负数据用语义色，游戏内叠加层保留自选底色、金色推荐和英雄头像。

## 关键文件

| 文件 | 管什么 |
|---|---|
| `overlay.html` | 叠加层窗口（透明、置顶、穿透）：选人推荐卡片 / 本局要点 / 局内提醒 / 死亡复盘；脚本内联（`<script type="module">`）；`?preview=1` 在浏览器里垫一张像游戏的背景预览 |
| `world.html` | 游戏画面里的野点框：盖满 Dota 那块屏，有框时每 20 毫秒拉 `/api/world`，SVG 描出刷新框（和按住 Alt 时 Dota 的黄框同一个）+ 框上边一块牌子写几秒；整个窗口点穿；`?preview=1&bg=图片` 塞假数据（HANDOFF 第 54 节） |
| `minimap.html` | 小地图野点（config `minimap_marks`，默认关）：盖在 Dota 小地图上，野区提醒到点时在野点上画圈 + 一行字（倒数页面自己走）；整个窗口点穿；`?scale=&left=&top=` 是窗口在 1080 下的左上角，`?preview=1&bg=图片` 塞假数据（HANDOFF 第 53 节） |
| `topbar.html` | 买活 / 大招计时条：盖在游戏顶栏，每个英雄头像下面一个买活小条、对面的再加一个大招小条（右键菜单改等级 / 勾减冷却）；Dota 时钟正下方一块野区倒数「拉野 7」（快照 `jungle_bar`，页面自己挑下一件，不接鼠标，HANDOFF 第 59 节），再下面一行抢莲花（`jungle_bar.lotus`，第 61 节）；字前面放 `jungle_bar` 给的图标地址（封野眼、莲花治疗莲花在 `/items/`，屯野 / 拉野在 `img/jungle/`，第 62、63 节；`?preview=1&clock=-55` 看封野）；脚本内联；`?scale=` 按屏幕高度换算、`?preview=1` 塞假数据 |
| `itembar.html` | 出装竖条（第 80 节）：贴 Dota 那块屏右边整局挂着，整个窗口点穿；快照 `item_bar`（`itembuild.bar`）：下一件放大 + 购买比例 + 「差 1600」/「钱够了」（钱够了整条亮起、金框闪两下，平时半透明）、之后 3 件（少买的灰掉 + 红字）、横线下面对面阵容的针对装（对面头像 + 这局比例 + 「平时 24」）；没有卡片底板，图标描黑边、字描黑影；脚本内联；`?scale=` 按屏幕高度缩放，`?preview=1` 塞假数据 |
| `img/jungle/` | 野区倒数的图标：`camp.png`（小地图小野野点，染成游戏里的黄色）、`creep_radiant.png` / `creep_dire.png`（近战小兵头像）；Liquipedia Commons 的游戏原图（dota2 gameasset），第 63 节 |
| `panel.html` + `panel.js` + `panel.css` | 控制面板（关闭即退出助手）。侧栏和 Ctrl+K 快捷操作、10 个 `.draft-slot` 编辑格（名字补全或 `#hero-picker` 按属性选人，第 108 节）、位置 / 阵营 / 识别模式、右侧预览和叠加层设置、底栏热键和设置窗口 |
| `mates.html` + `mates.js` + `mates.css` | 侧栏打开队友战绩独立页。左边查询历史，右边简况和最近 20 局，点一局看整局。地址栏 `#p=好友代码[&m=比赛编号]` |
| `counters.html` + `counters.js` + `counters.css` | 英雄克制与搭配共用窗口（第 95、97、101、103 节），从侧栏、Ctrl+K 或已选英雄头像打开。左边头像网格和搜索，右边克制两栏（`#英雄id`，点机制理由看官方原句）或同队组合榜（`#pairs` 每页 100 组，`#pairs/英雄id` 列全搭档，独立筛局数、按加成或胜率排序、搜搭档） |
| `view.js` | 叠加层内容的渲染（`renderOverlay` / `applyOverlayStyle` / `bindOverlayClicks` / `portrait` / `esc`），叠加层窗口和控制面板预览共用；装备图标片段（`★` 针对这局、`·` 之后常见、`✚` 按死法补、`✕` 别买、`✓` 已有，和 `domain/itembuild.py` 同一套记号）；出装一排图标（`tileHTML`，有 `usual` 时下面多一行「平时 24」、`less` 灰掉 + 红字，第 80 节）、头像 + 技能图标、小标签、柱子、进度条；`short` 行整句放 `title` 悬停（第 78 节） |
| `api.js` | 和 Python 通信：`connect`（SSE `/api/events`，自动重连）、`act(type, payload)`（POST `/api/action`）、`getJSON` |
| `base.css` | 配色等公共样式 |
| `extensions.js` | 控制面板「扩展」对话框，展示本机可用状态、安装进度、取消、选择目录、卸载和打开独立工具窗口（第 106 节） |
| `commentary.html` + `commentary.js` + `commentary.css` | 桌面控制面板「扩展 → 录像解说」，预览本机视频、编辑备注、对齐 `/api/commentary` 事件，经专用 preload 创建 FilmCraft 工程（第 107 节） |

## 对外接口（页面 ↔ 后端）

- 收：SSE `/api/events` 推完整快照（`Live.snapshot()`）；`/api/heroes`（帮认 / 补全）、`/api/config`（叠加层配置）、`/api/mates`、`/api/match/<编号>?p=`、`/api/counters`、`/api/counters/<英雄 id>`、`/api/counters/pairs`。
- 发：`act('动作名', {...})` → `Live.action`；`panel.js` 的 `run`、`topbar.html` 的 `send` 是它的包装。动作清单见 [app/live/CLAUDE.md](../dota_assistant/app/live/CLAUDE.md)。
- 和 Electron：通过 `window.overlayShell`（`electron/preload.js` 暴露）报固定 / 解锁、可点区域、开始 / 结束拖动、改大小。`setHitRects(rects, card)` 的 `card` 只在固定且显示选人卡片时传外框，供 Windows 裁剪窗口（第 109 节）。

## 对应测试 / 检查

- `tests/test_smoke.py`：前端每一处 `act` / `run` / `send` 调用都必须被归类、动作名都在 `Live.action` 分发表里；前端请求的每个 `/api/xxx` webui 都有；`mates.js` 发的 op webui 都认（扫 `web/*.js`、`web/*.html`、`electron/*.js`）。
- `tools/browser_check.py`（阶段验收 G6）：临时运行目录起服务，无头 Edge / Chrome 打开控制面板、叠加层、顶栏、队友战绩页、英雄克制页，收控制台报错。
- `tests/test_webui.py` 覆盖后端视图；页面本身没有 JS 单测。

## 注意事项 / 坑

- 改了 JS 跑 `node --check`（根 CLAUDE.md 规则）；`overlay.html` / `topbar.html` 的脚本是内联的，`node --check` 管不到，用 `tools/browser_check.py` 看控制台报错。**改了能点的界面要起 Electron 用真鼠标点一遍**。
- 穿透切换不能靠页面 `mouseover` / `mouseout`：窗口一从穿透切到接鼠标 Chromium 就补发一次 `mouseout`，按钮永远点不到。现在是页面报「可点区域」、Electron 主进程按系统光标位置切（HANDOFF 第 14 节）。布局变了要重报区域。
- 选人推荐放不下时上下滚、不缩小字，「推荐」「针对这局」能收起成小头像；叠加层最窄 400（HANDOFF 第 46 节，和 `electron/main.js` `MIN_WIDTH`、`app/live/consts.OVERLAY_WIDTH` 一致）。
- 推荐卡片头像上的 × 是「这局不想玩」（`skip_hero`），点名字恢复（HANDOFF 第 44 节）。
- 控制面板「语音」开关现在 `hidden`（玩家决定默认关，HANDOFF 第 2 节当前状态）。
- 拼 HTML 的动态文字用 `view.js` 导出的 `esc()` 转义。
- 打包时 `web/` 整个复制进产物（`packaging/build.py`），本目录的文件都会被带上。

## 设计记录（原「相关 HANDOFF 节」）

本模块的设计 / 验证 / 待验证记录在 [NOTES.md](NOTES.md)（2026-11-04 从 HANDOFF 拆过来，节号不变）。下面列的节号不在本目录 NOTES 里的，按 [HANDOFF 节号索引](../docs/HANDOFF.md#节号索引) 找。

- HANDOFF 第 12 节（界面改版：网页 + Electron）、第 14 节（叠加层拖动 / 固定）、第 23 节（底色 / 不透明度）
- HANDOFF 第 22.1 / 22.2 节（适配屏幕、拉宽、拖到副屏）、第 24.1 节（剩余位置展开收起）
- HANDOFF 第 31 / 32.1 节（顶栏小条）、第 34 节（装备图标）、第 37.2 节（叠加层帮认）
- HANDOFF 第 38.1 节（队友战绩独立页）、第 42 节（顶栏计时开关）、第 44 节、第 46 节

## 变更记录 (Changelog)

- 2026-11-02 11:18:41：初建，内容来自 HANDOFF 第 4、12、14 节 + 页面文件头注释。
- 2026-11-04：HANDOFF 按模块拆分，过程记录搬进各模块 `NOTES.md`；「相关 HANDOFF 节」改成「设计记录」，指向 NOTES 和 HANDOFF 节号索引。
