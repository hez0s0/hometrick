# SonarQube Cloud Setup (GitHub)

This repository runs SonarQube Cloud analysis via GitHub Actions ([.github/workflows/sonar.yml](../.github/workflows/sonar.yml)) using [sonar-project.properties](../sonar-project.properties).

## Free Tier Notes

- **Public projects:** Unlimited lines of code (LOC).
- **Private projects:** A Free tier organisation shares a **50k LOC** limit across all private projects in that organisation.

---

## 1. Bind the GitHub Repository in SonarQube Cloud

1. Log in to [SonarQube Cloud](https://sonarcloud.io/).
2. Click **`+`** (top right) -> **Analyze new project** and import `ht-ha-bridge` from GitHub (or delete any old unbound manual project with the same key first so it binds cleanly to GitHub for native PR decoration).
3. In the project's **Administration** -> **Analysis Method**, disable **Automatic Analysis** so it does not conflict with GitHub Actions CI scans.

## 2. Add `SONAR_TOKEN` to GitHub Secrets

1. In SonarQube Cloud, go to **My Account** -> **Security** and generate a user token (e.g. `github-actions`).
2. In your GitHub repository, go to **Settings** -> **Secrets and variables** -> **Actions** -> **New repository secret** and add:
   - `SONAR_TOKEN`: the generated token.

## 3. Configuration Files

- [sonar-project.properties](../sonar-project.properties): sets `sonar.host.url`, `sonar.organization`, `sonar.projectKey`, `sonar.sources`, `sonar.tests`, Python version, and exclusions.
- [.github/workflows/sonar.yml](../.github/workflows/sonar.yml): runs `pytest` with `pytest-cov` (`coverage.xml`) on pushes to `main`, PRs, and manual dispatches, then runs `SonarSource/sonarqube-scan-action@v5`.

## 4. Local Scan (Optional)

Run the official scanner container locally without installing `sonar-scanner`:

```powershell
$env:SONAR_TOKEN = "<your-token>"
docker run --rm -e SONAR_TOKEN="$env:SONAR_TOKEN" -v "${PWD}:/usr/src" sonarsource/sonar-scanner-cli
```

*(Swap `docker` for `podman` if Podman is your active daemon.)*

## 5. Retrieve Open Issues via API

Print all open SonarQube Cloud issues to the console (no token is printed):

```powershell
$env:SONAR_TOKEN = "<your-token>"
$r = Invoke-RestMethod "https://sonarcloud.io/api/issues/search?componentKeys=hez0s0_ht-ha-bridge&resolved=false&ps=100" -Headers @{ Authorization = "Bearer $env:SONAR_TOKEN" }
"Total: $($r.total)"
$r.issues | ForEach-Object { "$($_.severity) | $($_.rule) | $($_.component.Split(':')[1]):$($_.line) | $($_.message)" }
```

*(Append `| Set-Clipboard` to the last line to copy the list directly to your clipboard.)*
