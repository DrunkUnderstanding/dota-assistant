# Dota 2 选人助手

简体中文 | [English](README.en.md)

天梯全英雄选择的选人阶段，识别屏幕上双方已选的英雄，告诉你**这个位置拿谁**、为什么。推荐显示在游戏画面上的半透明叠加层里，选完人接着给这局怎么打、出什么装。

![选人阶段：对面每亮一个英雄，叠加层实时更新推荐和理由](docs/assets/demo-draft.gif)

*演示用的是一局真实天梯的选人顺序，叠加层跟着每一手刷新。全分辨率静图见 [demo-draft-still.png](docs/assets/demo-draft-still.png)。*

- **选人**：识别双方已选和禁用的英雄，按位置推荐。熟练和不熟练的英雄各看「胜率最高」「克制最强」，还能查英雄克制、搭配和对面分路
- **局内**：屏幕右侧显示下一件装备和还差多少钱，顶栏显示买活和大招计时。死亡复盘和出装提醒卡片默认不弹，想看可在 `config.toml` 里设 `ingame_tips = true`
- **依据**：只统计当前版本的天梯对局，7.42 和 7.42a 分开算。默认取最近两周超凡入圣～冠绝一世的数据，补丁上线不足两周就从上线时算起。个人生涯局数用来分组，个人胜率不参与打分
- **只读截图和 Valve 官方的 GSI**：不读游戏内存、不注入、不代替操作

## 快速开始

### 免安装版（推荐）

1. 从 [Releases](https://github.com/DrunkUnderstanding/dota-assistant/releases/latest) 下 `Dota选人助手-<版本>.zip`，解压到**有写权限**的文件夹（别放 Program Files）
2. 双击 `Dota选人助手.exe`，首次弹出的「设置」里填 Steam 好友代码；STRATZ token 和 AI 的 Key 都可以不填
3. Steam 里 Dota 2 → 属性 → 启动选项，加 `-gamestateintegration`；游戏内显示模式改「无边框窗口」，社交里打开「公开比赛数据」
4. 以后每次打游戏前双击 exe。有新版本时控制面板会提示，点「更新并重启」自己升级（配置、数据、日志都保留）

选人推荐、分路预测和计时不需要 Key。对线胜负、起手装、强势期和同分段出装节奏需要 STRATZ 数据；AI 打法可用已登录的 Claude Code 或在「设置」里配置 API。

### 从源码

需要 Python 3.11+（[python.org](https://www.python.org/downloads/)，勾选 Add to PATH）和 Node.js 18+（[nodejs.org](https://nodejs.org)）。

```
git clone https://github.com/DrunkUnderstanding/dota-assistant.git
cd dota-assistant
pip install -r requirements.txt
npm install --prefix electron
.\启动助手.bat
```

第一次运行会生成 `config.toml`（控制面板会弹「设置」）、找 Dota 目录写 GSI 配置、拉数据，然后打开控制面板和叠加层。游戏设置同上面第 3 步。之后每次双击 `启动助手.bat` 就行。

### 校准识别

没有校准文件或换分辨率后识别不准时，选人阶段按 `F10` 保存原始分辨率截图。在助手目录里按版本任选一条命令：

```
.\Dota选人助手.exe calibrate shots\你的截图.png
python -m dota_assistant calibrate shots\你的截图.png
```

依次框天辉、夜魇的第一个和最后一个英雄头像。再打几局、用叠加层上闪金光的「?」纠正几次，识别会准很多。完整步骤见 [docs/USAGE.md](docs/USAGE.md)。

## 热键

| 热键 | 作用 |
|---|---|
| F7 | 解锁叠加层（可拖动 / 改宽度）/ 固定位置 |
| F8 | 显示 / 隐藏叠加层 |
| F9 | 立即重新识别（开启语音后会再念一遍推荐） |
| F10 | 存一张全屏截图到 `shots/`（校准素材） |
| F6 | 再看一次本局要点；选人时翻页 |

在控制面板「设置」里可改，保存后生效。

## 常见问题

- **叠加层看不到**：游戏不是无边框窗口，或按了 F8，或已经在游戏中（非选人阶段自动隐藏）
- **识别全是空位**：重新校准；或者用叠加层上的「?」教几次，必要时调低 `match_threshold`
- **没声音**：语音默认关，`config.toml` 写 `voice = true`；系统还要有中文语音包
- **出了问题**：控制面板点「打开日志」（或 `python -m dota_assistant logs`），把最新的日志发给开发者

其余问题和细节见 [docs/USAGE.md](docs/USAGE.md)。

## 文档

- 详细用法（安装、校准、教学、各项功能、命令行、推荐算法）：[docs/USAGE.md](docs/USAGE.md)
- 开发进度和下一步：[docs/HANDOFF.md](docs/HANDOFF.md)；架构和模块索引：[CLAUDE.md](CLAUDE.md)；开发约定：[CONTRIBUTING.md](CONTRIBUTING.md)

## 交流 / 参与开发

- **QQ 群：1132307638**（使用交流、反馈 bug、讨论新功能）
- 想加功能或修 bug：先看 [CONTRIBUTING.md](CONTRIBUTING.md)，欢迎提 PR
- 也可以直接在 [Issues](https://github.com/DrunkUnderstanding/dota-assistant/issues) 里提

## 许可证

[MIT](LICENSE)
