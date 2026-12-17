# Operations

- Pipeline schedule: GitHub Actions cron `7,37 * * * *` UTC.
- Freshness target: published data under 60 minutes old; UI warns after 90.
- If GDELT fails, the workflow fails visibly and the previous Pages
  deployment stays live.
- Scheduled workflows in public repositories are disabled after 60 days
  without repository activity; check the Actions tab if data goes stale.
- No secrets are required for Phase 0. Future key-bearing sources must use
  Actions secrets, never frontend code.
