# HomeTrick — To-Do

## MUST
- Review i18n support.

## SHOULD / Nice to Have

- [ ] **HA match event notifications**: Add a Home Assistant automation listening to `hattrick_match_event` for goal/match-start/full-time alerts.
- [ ] **HACS release tagging**: Add a GitHub release/tag flow so future updates can be pulled directly via HACS instead of `scp`.
- [ ] **Export history / archiving**: Optionally archive or timestamp `exports/` dossiers per matchday if you want to compare squad/training progression over time.
- [ ] **Multi-team / youth team check**: If managing multiple teams or a youth academy, verify `--team-id` and `TEAM_ID` handling.
- [ ] **Auto-deploy Scaleway proxy via GitHub Actions**: Automate building, testing, and deploying `proxy/` to Scaleway Serverless Functions on pushes to `main` touching `proxy/**`.
  - **Agent prompt:** `Add a GitHub Actions workflow (.github/workflows/deploy-proxy.yml) triggered on push to main (paths: proxy/**) and workflow_dispatch that runs node --test proxy/test/proxy.test.ts, installs TypeScript in proxy/, runs npm run build, zips package.json and dist/, and uploads/deploys the archive to Scaleway Serverless Functions using Scaleway's official CLI/action (reading SCW_ACCESS_KEY, SCW_SECRET_KEY, SCW_DEFAULT_PROJECT_ID, SCW_REGION, and SCW_FUNCTION_ID from GitHub Actions Secrets — never hardcode secrets or IDs). Document the required least-privilege Scaleway API key permissions and GitHub Secrets setup in docs/proxy-deployment.md using British English.`
