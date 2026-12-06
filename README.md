# OVH VPS watcher

Sends a push notification to your phone as soon as an OVHcloud VPS (8 GB RAM or more) can be ordered **with Linux** in Europe (Warsaw, Germany, France, Milan or London).

It checks OVH's public API every 10 minutes using GitHub Actions. It's free and nothing needs to run on your computer.

- You get **one** notification when stock appears, not one every 10 minutes. If the stock disappears and comes back, you get another.
- Tapping the notification opens the OVH configurator for that plan.
- Windows-only availability is ignored (OVH often shows "available" for Windows while Linux is sold out).

## Setup (about 10 minutes)

### 1. Install ntfy on your phone

1. Install the **ntfy** app (Android: Google Play or F-Droid; iPhone: App Store). It's free and needs no account.
2. Make up a long, random topic name that nobody can guess, e.g. `ovh-vps-gacek-7Qm2x9Lp`. Anyone who knows the name can read the messages, so don't use something obvious.
3. In the app, tap **+ / Subscribe to topic** and enter that name.

### 2. Put the code on GitHub

1. Create a new repository on GitHub, e.g. `ovh-vps-watch`.
   - **Public is recommended:** GitHub Actions minutes are unlimited for public repos. The code contains no secrets; your ntfy topic is stored as a secret (step 3).
   - **Private** also works, but checking every 10 minutes uses about 4,300 of the 2,000 free minutes a month. If you go private, change the cron line in `.github/workflows/watch.yml` to `*/30 * * * *`.
2. Upload all files from this folder, keeping the `.github/workflows/watch.yml` path.

### 3. Add your ntfy topic as a secret

In the repository: **Settings → Secrets and variables → Actions → New repository secret**

- Name: `NTFY_TOPIC`
- Value: your topic name from step 1

### 4. Test it

**Actions** tab → **Watch OVH VPS stock** → **Run workflow** → tick **Send a test notification** → **Run workflow**.

Within a minute your phone should show "OVH VPS watcher: test". Open the run's log to see what's available right now.

After that it runs on its own every 10 minutes. GitHub sometimes delays scheduled runs by a few minutes.

## Changing what it watches (optional)

**Settings → Secrets and variables → Actions → Variables → New repository variable**:

| Variable | Default | Example |
| --- | --- | --- |
| `PLANS` | `vps-2027-model2,vps-2027-model3,vps-2027-model4` | add `vps-2027-model1` for the 4 GB plan |
| `DATACENTERS` | `WAW,DE,GRA,RBX,SBG,UK,EU-SOUTH-MIL` | `WAW,DE` for Poland and Germany only |
| `INCLUDE_LOCAL_ZONES` | (off) | `1` to also watch Local Zones (no daily backup, fewer features) |
| `OVH_SUBSIDIARY` | `PL` | country shop used for the configurator link |

## When you've bought your VPS

**Actions → Watch OVH VPS stock → ⋯ → Disable workflow**, or delete the repository.

## Run it locally (optional)

```bash
NTFY_TOPIC=your-topic python3 watch.py      # one check
DRY_RUN=1 python3 watch.py                  # print instead of notifying
python3 -m unittest discover -s tests       # tests
```

Only Python's standard library is used.

## Notes

- Data source: `https://eu.api.ovh.com/v1/vps/order/rule/datacenter`, OVH's public API, no account needed. If it fails, the watcher falls back to the endpoint the OVH website's configurator uses.
- This only notifies you. It never orders or pays for anything.
