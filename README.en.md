# Dota 2 Draft Assistant

[简体中文](README.md) | English

A Windows overlay for **ranked All Pick**: it reads the draft screen, works out who you should pick in your role, and tells you **why** — counters, synergies and your own hero pool, with the mechanic behind every reason quoted from Valve's own ability text.

Everything runs locally. It only looks at your screen and listens to Valve's official Game State Integration.

![Draft phase: each enemy pick updates the recommendation and its reasons in real time](docs/assets/demo-draft.gif)

*Recorded from a real ranked draft — the overlay refreshes after every pick. Full-resolution still: [demo-draft-still.png](docs/assets/demo-draft-still.png).*

> **Note:** the interface is currently **Chinese-only**. The English README explains what the tool does and how to run it; the overlay and control panel are not translated yet. If you want to use it and need English, open an issue — it moves up the list.

---

## What it does

**Draft phase**

- Recognizes both teams' already-picked heroes from the draft screen, and the bans.
- Recommends heroes for **your position** (1–5), split into "your heroes" (from your own match history) and "other options".
- Every recommendation carries its reasons, colour-coded: counters / synergizes with / is countered by / easy to counter-pick / your own win rate on it.
- Predicts **which lane each enemy hero will play**, and highlights the one you are laning against.
- After you lock in: how to lane against your opponent (their control and cooldowns, what you can interrupt, melee vs ranged, their escape), opening items, power spikes, core item order, and the items to build specifically against this lineup.

**In game**

- Buyback timers for all ten heroes (yours computed from GSI, others one click when you see them buy back).
- Enemy ultimate cooldown timers.
- Item advice every time you die, including an item matched to *how* you died.
- Death review: how much HP you lost in the last few seconds, how long you were stunned or silenced, whether your BKB / blink / ultimate was used, what it cost you.
- AI game plan after the draft (Claude Code subscription, Anthropic API key, or any OpenAI-compatible endpoint).

## Safety

A third-party Dota tool has to earn trust, so this is the exact boundary:

- **Reads:** screen captures of the game window, and Valve's official **Game State Integration** pushes.
- **Does not:** read game memory, inject into the process, simulate input, or display anything a player could not see themselves.
- Some timers (enemy ultimates, other players' buybacks) need **one click from you** when you see them happen, because GSI does not expose that information. The tool never guesses at hidden data.

## Where the numbers come from

- **Counter / synergy / per-position strength:** the last two weeks of ranked matches at Divine–Immortal, sourced from OpenDota and STRATZ.
- **Your own data:** your last ~300 ranked games, win rate and performance per hero per position.
- **Mechanics:** Valve's own ability and item text, refreshed when the game patch changes — every mechanical claim links back to the original line.

Recommendations are combined in log-odds space and reported as an approximate win-rate delta, e.g. `counters Phantom Lancer (+5.5%)`.

## Requirements

- Windows 10 / 11
- Dota 2 set to **Borderless Window** (an overlay cannot cover exclusive fullscreen)
- *Portable build:* nothing else
- *From source:* Python 3.11+, Node.js 18+

## Quick start (portable build)

Download `Dota选人助手-<version>.zip` from [Releases](https://github.com/DrunkUnderstanding/dota-assistant/releases/latest).

1. Unzip into a folder you can write to (not `Program Files`).
2. Run `Dota选人助手.exe`. A setup dialog appears on first launch.
3. In Steam, right-click Dota 2 → Properties → Launch Options, add `-gamestateintegration`.
4. In Dota 2: Video → Display Mode → **Borderless Window**.
5. In Dota 2: Social → enable **Expose Public Match Data** (needed to read your recent heroes).

The assistant writes its own GSI config and finds the Dota install directory. Data, logs and screenshots stay in the folder you unzipped into.

Optional keys, both stored locally in `config.toml` and never sent anywhere except the service they belong to:

- **STRATZ token** — unlocks lane win rates, opening items, power spikes and same-bracket build timing.
- **AI key or Claude Code login** — unlocks the AI game plan.

Without them the pick recommendations, enemy lane prediction, mechanic reminders, situational items and timers all still work.

## From source

```bat
git clone https://github.com/DrunkUnderstanding/dota-assistant.git
cd dota-assistant
pip install -r requirements.txt
cd electron && npm install && cd ..
启动助手.bat
```

`启动助手.bat` creates `config.toml` on first run, installs dependencies, installs the GSI config, refreshes data and opens the control panel plus the overlay.

Dota's draft screen layout differs per resolution and per UI scale, so the first run needs a one-time **calibration**: take a fullscreen screenshot during a draft, then

```bat
python -m dota_assistant calibrate shots\your-shot.png
```

box the first and last hero portrait of each team; the rest are interpolated. Recognition accuracy improves a lot after you correct a few drafts by hand — corrections are stored as templates.

## Hotkeys

| Key | Action |
|---|---|
| `F7` | Unlock / lock the overlay (drag and resize) |
| `F8` | Show / hide the overlay |
| `F9` | Re-run recognition and repeat the recommendation |
| `F10` | Save a fullscreen screenshot for calibration |
| `F6` | Re-read this game's key points; page through cards during the draft |

All rebindable in the control panel.

## Command line

```bat
python -m dota_assistant suggest --enemy PA,Axe,Crystal%20Maiden --pos 1
python -m dota_assistant suggest --enemy PA,Axe,CM,Lion,SF --pos 1 --me Drow --side radiant
python -m dota_assistant demo       :: preview the overlay without Dota running
python -m dota_assistant backtest   :: evaluate recommendations on unseen matches
python -m dota_assistant kb hero Slark / kb item BKB / kb find "true strike"
```

## Limitations

- Windows only. The overlay, hotkeys and screen recognition are all Windows-specific.
- Borderless window only.
- **Chinese interface.** Hero names, item names and all UI text are Chinese.
- Counter and synergy data follow the current patch; a fresh major patch needs a data refresh before the numbers are meaningful.

## Contributing

The project is in Chinese for docs and comments. Issues and PRs in English are welcome. The architecture is layered (`core` → `sources` → `kb` → `ai` → `domain` → `vision`/`game` → `research` → `app` → `cli`) and each module has a `CLAUDE.md` describing its responsibility; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
