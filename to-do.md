# Hattrick Home Assistant Bridge — To-Do

## MUST

- Deal with CHPP licence, must be hidden somehow!
- Incremental? Optimise download.
- Make sure language pull is adequate and not all langs.
- [ ] **Deploy integration to Home Assistant**: Copy `custom_components/hattrick` to `<ha-config>/custom_components/` (or install via HACS) and restart Home Assistant.
- [ ] **Complete Home Assistant OAuth setup**: Add the **Hattrick** integration under **Settings -> Devices & Services -> Add Integration** and complete the CHPP PIN flow.
- [ ] **Verify `sensor.hattrick_status` & Lovelace dashboard**: Confirm the entity state/attributes populate and render properly in `examples/dashboards/hattrick_dashboard.yaml`.
- [ ] **Verify `hattrick.export_markdown` service**: Trigger the service from Home Assistant Developer Tools and confirm files are written to `/config/exports/hattrick`.
- [ ] **Verify live match polling**: Observe a real match window (`kickoff - 5m` through `FINISHED`) to confirm 60s polling, `hattrick_match_event` bus events, and automatic post-match Markdown export.

## SHOULD / Nice to Have

- [ ] **HA match event notifications**: Add a Home Assistant automation listening to `hattrick_match_event` for goal/match-start/full-time alerts.
- [ ] **HACS release tagging**: Add a GitHub release/tag flow so future updates can be pulled directly via HACS instead of `scp`.
- [ ] **Export history / archiving**: Optionally archive or timestamp `exports/` dossiers per matchday if you want to compare squad/training progression over time.
- [ ] **Multi-team / youth team check**: If managing multiple teams or a youth academy, verify `--team-id` and `TEAM_ID` handling.
