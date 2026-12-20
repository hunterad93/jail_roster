# jail_roster

Scrapes Montana county jail rosters and serves a searchable site on Cloud Run.

## Infrastructure not captured in code

GCP project: `magnetic-mender-389117`, region `us-west1`.

### Deploy
Manual Cloud Build submit (no GitHub trigger). `SHORT_SHA` must be passed explicitly:

```
gcloud builds submit --project magnetic-mender-389117 --config=cloudbuild.yaml --substitutions=SHORT_SHA="$(git rev-parse --short HEAD)" .
```

### Cloud Scheduler (set up by hand, not in repo)
Both jobs `POST` to `https://jail-roster-955279274826.us-west1.run.app/api/scrape` with an OIDC token
for `public-jail-roster-database@magnetic-mender-389117.iam.gserviceaccount.com`. Timezone America/Denver.

| Job | Schedule | Runs |
|---|---|---|
| `jail-roster-weekday` | `50 8,12 * * 1-5` | 2/day Mon–Fri |
| `jail-roster-weekend` | `50 8,12 * * 0,6` | 2/day Sat–Sun |

About 61 runs/month (weekdays cut from 6/day to 2/day on 2026-12-20). Changing frequency directly affects ScraperAPI usage (below).
`gcloud scheduler jobs run <job> --location us-west1` fires an extra production scrape (uses credits).

### Alerting
Cloud Monitoring policy `Jail Roster Scraper Failure` (log match on `Failed to scrape`) emailed on every
failure. Disabled (not deleted) on 2026-12-20; scraper health is reviewed by a weekly AI scheduled task instead.

### GCS bucket `gs://jail-roster-data-magnetic-mender`
- `inmates.csv`, `sync_status.csv`: live data, overwritten every scrape (see `jail_roster/storage.py`).
- `archive/YYYY-MM-DD/*.csv.gz`: previous versions snapshotted before each overwrite. Nothing reads these.
- Lifecycle rule (set by hand, 2026-09-27): delete objects under `archive/` older than 365 days.
  Archive-class storage was considered and rejected: at ~6 MB/month, transition op costs exceed savings.

### ScraperAPI
Free plan: 1,000 credits/month, billing cycle resets on the 1st (~13:35 UTC). Pay-as-you-go is off, so
running out just makes proxied scrapes fail until reset. Key is in Secret Manager as `SCRAPER_API_KEY`.
Check usage: `curl "https://api.scraperapi.com/account?api_key=<key>"`.

Only Gallatin uses it every run (xsrf token + one page = 2 credits); Lewis & Clark, Wheatland (2 requests)
and Park fetch directly and fall back to the proxy only if blocked (`http_get_with_fallback` in `base.py`).
Expect ~120 credits/month from Gallatin, up to ~300 while Wheatland and Park are blocked from Cloud Run
(they were as of 2026-12-19); much more means something else is falling back or retrying.

## Checking county sites by hand
Use Claude in Chrome (the user's real Chrome), not the built-in Claude browser. Cloudflare-protected
rosters block the built-in browser like a bot, so it can't tell a site-wide outage apart from a bot block.
Missoula is paused in `PAUSED` (`jail_roster/scrapers/__init__.py`) since 2026-12-10 for this reason:
browsers can use its "ALL" postback, automated clients get a Cloudflare 403.
