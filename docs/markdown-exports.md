# Markdown Exports & CHPP API Reference

This document maps every section in the generated Markdown dossiers (`exports/*.md`) to the extracted fields and the underlying **Hattrick CHPP XML endpoints** (via `pychpp`) implemented in [`custom_components/hometrick/reports/`](../custom_components/hometrick/reports/fetch.py) (invoked via [`client.py`](../custom_components/hometrick/client.py)).

## Overview & Rate-Limit Design

| Dossier | Trigger | Default in HA? | Purpose |
| :--- | :--- | :--- | :--- |
| `01_squad_and_training.md` | `cli.export_md` / `hometrick.export_markdown` | Yes (on post-match `LIVE` -> `FINISHED` or manual service call) | Squad skills, traits, training, finances, staff, arena, fans, Youth Academy |
| `02_next_match_scouting.md` | `cli.export_md` / `hometrick.export_markdown` | Yes | Upcoming fixture, submitted orders, sector comparison, recent 5 matches for both clubs |
| `03_series_and_strategy.md` | `cli.export_md --series` (`include_series=True`) | No (opt-in) | Series standings, full schedule, all 8 clubs' squad TSI/wages, club transfer totals |

All heavy dossier endpoints are called **only** inside `HattrickClient.export_markdown()`, never inside the Home Assistant 15-minute / 60-second `fetch_status()` poll loop.

---

## 1. `01_squad_and_training.md`

| Section | Extracted Data | `pychpp` Method | CHPP XML Endpoint |
| :--- | :--- | :--- | :--- |
| **YAML Frontmatter** | `generated_at`, `team_id`, `team_name`, `season` (HT global), `week`, `report` | `xml_team_details` | `teamdetails` |
| **1. Club, Training & Economy Summary** | Club name/ID, league/series, arena name & seat breakdown, fan club name/members, training type/intensity/stamina share, head coach, team spirit, self-confidence, cash/expected cash/weekly net, squad size/total TSI/total wage | `xml_team_details`, `xml_training`, `xml_economy`, `xml_arena_details`, `xml_fans`, `xml_players` | `teamdetails`, `training`, `economy`, `arenadetails`, `fans`, `players` |
| **2. Tactical Formation Experience** | Experience levels (`1–20`) for all 10 formations (`4-4-2` through `2-5-3`) | `xml_training` | `training` |
| **3. Full Player Roster (Skills 1–20)** | Shirt `#`, name, `age.days`, TSI, form, stamina, specialty, all 7 skills (`GK`, `DEF`, `PM`, `WIN`, `PAS`, `SCO`, `SP`), experience/leadership, health/cards, weekly wage, last match stars & minutes | `xml_players(..., include_match_info=True)` | `players` |
| **Weekly Finances** | Current week vs. last week breakdown: Spectators, Sponsors, Sold Players, Total Income, Arena, Player Wages, Staff, Youth, Bought Players, Total Costs, Weekly Net | `xml_economy` | `economy` |
| **Staff** | Staff member name, role (`Assistant Coach`, `Medic`, `Spokesperson`, `Sports Psychologist`, `Form Coach`, `Financial Director`, `Tactical Assistant`), level, weekly cost | `xml_staff_list` | `stafflist` |
| **Additional Player Details** | Agreeability / Aggressiveness / Honesty, loyalty, mother club bonus (`Yes`/`No`), career goals / hattricks, transfer-listed status | `xml_players` | `players` |
| **4. Youth Academy** *(only when `team.youth_team.id > 0`)* | Youth team name/ID, youth league name, youth player name, `age.days`, promotion eligibility (`can_be_promoted_in`), specialty, and revealed/max potentials (`current/max`) for all 7 skills | `xml_youth_team_details`, `xml_youth_player_list(..., action_type="details")` | `youthteamdetails`, `youthplayerlist` |

---

## 2. `02_next_match_scouting.md`

| Section | Extracted Data | `pychpp` Method | CHPP XML Endpoint |
| :--- | :--- | :--- | :--- |
| **YAML Frontmatter** | `generated_at`, `team_id`, `team_name`, `opponent_id`, `opponent_name`, `season`, `week`, `report` | `xml_team_details`, `xml_matches` | `teamdetails`, `matches` |
| **1. Fixture Overview** | Match ID, competition (`League`, `Cup`, etc.), kickoff timestamp (local timezone), venue (`Home`/`Away`), opponent name/ID/series, opponent Power Rating & unbeaten streak, lineup orders given (`Yes`/`No`) | `xml_matches`, `xml_team_details(team_id=opponent_id)` | `matches`, `teamdetails` |
| **Submitted Match Orders** *(when available)* | Attitude (`PIC`, `Normal`, `MOTS`), tactic, starters assigned, set pieces taker, captain, conditional orders count | `xml_match_orders` (with raw `request(file="matchorders")` fallback) | `matchorders` |
| **2. Sector Rating Comparison** | Latest, 5-match average, and matchup delta across all 7 sectors (Midfield, Right/Central/Left Defence vs. Opponent Left/Mid/Right Attack, and vice versa) | `xml_match_details` (last 5 finished matches per club) | `matchdetails` |
| **3. Recent Matches — Our Club** | Match ID, date, competition, venue, opponent, result, formation, tactic + skill, set pieces taker, all 7 sector ratings | `xml_matches`, `xml_match_details`, `xml_match_lineup` | `matches`, `matchdetails`, `matchlineup` |
| **4. Recent Matches — Opponent** | Same columns for the opponent's last 5 finished matches | `xml_matches`, `xml_match_details`, `xml_match_lineup` | `matches`, `matchdetails`, `matchlineup` |

---

## 3. `03_series_and_strategy.md` (`--series` / `include_series=True`)

| Section | Extracted Data | `pychpp` Method | CHPP XML Endpoint |
| :--- | :--- | :--- | :--- |
| **YAML Frontmatter** | `generated_at`, `team_id`, `team_name`, `series_name`, `season`, `week`, `report` | `xml_team_details`, `xml_league_details` | `teamdetails`, `leaguedetails` |
| **1. Series Standings** | Position, team, played, W/D/L, goals for/against, points | `xml_league_details` | `leaguedetails` |
| **2. Club Schedule** | All 14 league rounds for our club: round, kickoff date, home/away teams, score (or `-` for upcoming) | `xml_league_fixtures` | `leaguefixtures` |
| **3. Series Squad Benchmarks** | Squad size, total TSI, and total weekly wage for all 8 clubs in the series, sorted by total TSI | `xml_players` (per rival team; reuses already-fetched players for our club) | `players` |
| **4. Club Transfer Totals** | Total buys (count & sum), total sales (count & sum), net transfer balance | `xml_transfers_team` | `transfersteam` |

---

## 4. Home Assistant `sensor.hometrick_status` (`fetch_status()`)

For completeness, the periodic Home Assistant sensor uses a minimal set of endpoints:

- **Idle / Scheduled (every 6h, 1h if lineup unset within 6h of kickoff, plus automatic wakeup at `kickoff - 5m`)**: `xml_team_details`, `xml_league_details`, `xml_economy`, `xml_training`, `xml_matches`
- **Live / Imminent (`kickoff - 5m`, 60s–5m via `next_event_minute`)**: initial transition runs the full snapshot plus `xml_live`; subsequent live polls query **only `xml_live`** (reusing cached club data and sleeping to `next_event_minute`, capped at 5m) until full time, then resume full idle refreshes (with a 15-minute post-kickoff fallback if no live data appears)
- **Finished-match cache & opt-in auto-export**: `xml_match_details` and `xml_match_lineup` for finished matches are cached in memory across exports; automatic post-match export is opt-in via the Home Assistant integration options (`auto_export_after_match`)

---

## Known CHPP / `pychpp` Notes & Fallbacks

- **`matchorders` `ValueError` fallback**: `pychpp.CHPP.xml_match_orders` can raise `ValueError` when `<PlayerOrderExtraInteger>` is empty in XML. `_fetch_match_orders()` catches `ValueError` and falls back to `self.chpp.request(file="matchorders", ...)` to parse `Attitude`, `TacticType`, `Positions`, `SetPieces`, `Captain`, and `PlayerOrders`.
- **Opponent coach details**: `xml_team_details` only exposes `trainer.id` for other clubs, and Hattrick's `playerdetails` returns error `(64)` for opponent coaches, so Fixture Overview reports opponent `power_rating.value` and `number_of_undefeated` instead.
- **Season number**: YAML frontmatter uses Hattrick's global season number computed from the HT epoch (`1997-09-22`), which differs from local league season numbers (e.g., global `96` vs. España `84`).
