# oci-watch

Check the health of a Linux VM and see what Oracle has reported for the month. One command writes a terminal summary and a self-contained HTML dashboard. No web server, agent service or API key is needed.

## Quick start

Use an OCI Linux VM with Python 3.10+, venv, pip and a systemd user session. The installer runs as your current user. It creates a Python environment, installs the OCI SDK and starts a five-minute timer. It makes no changes in Oracle IAM.

```sh
git clone https://github.com/donkhoanguyen/oci-watch.git
cd oci-watch
./install.sh
~/.local/bin/oci-watch
```

Open `~/.local/share/oci-watch/dashboard.html` in a browser or read `status.txt` in the same folder. Reopen the file to see a newer snapshot. Use `~/.local/bin/oci-watch --billing` to refresh the cost immediately. By default, a successful billing query is cached for a day or until the UTC month changes. After an error the timer retries billing after 15 minutes.

Example output with synthetic values

```text
OCI cost this month: 1.25 USD
Tenancy cost through 2026-05-03 · checked May 04 08:00 UTC
CPU: 6.0%  (2 CPUs · 1 s sample)
RAM: 2.0 GiB  (9.5 GiB available)
Root disk: 9.0 GiB  (35.0 GiB free)
```

## Optional read-only billing

Local metrics work without billing permissions. The SDK uses the instance principal to request daily cost summaries from the [OCI Usage API](https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/costanalysisoverview.htm). This grants visibility into **the whole tenancy** to software and users able to act as the VM. Only enable it on a trusted host. See [Oracle's instance principal guidance](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/callingservicesfrominstances.htm).

1. In the default identity domain create a dynamic group named `vm-billing` matching only `instance.id = '<your-instance-ocid>'`. Replace the placeholder with the instance OCID.
2. In the tenancy root add the statement below to a policy for that group.
3. Once IAM changes propagate, run `~/.local/bin/oci-watch --billing`.

```text
Allow dynamic-group vm-billing to read usage-report in tenancy
```

**Unknown** means the query failed, returned incomplete data or had no rows. The dashboard shows the latest date Oracle returned. Charges can arrive late. For details, check [Cost Analysis](https://cloud.oracle.com/account-management/cost-analysis).

For A1 shapes the dashboard separately estimates allocated hours for this VM. It assumes uninterrupted operation at the current size from creation or month start, whichever came later. The hypothetical USD price assumes this is the sole A1 instance on pay-as-you-go. It excludes storage, networking, credits, taxes and other services. Check your [free tier terms](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) and the [CPU](https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?partNumber=B93297&currencyCode=USD) and [memory](https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?partNumber=B93298&currencyCode=USD) rate cards before relying on the constants in watch.py.

## What stays on disk

The 30-day SQLite history stores CPU samples, RAM used (total less available) and root filesystem usage. The first run imports any accessible CPU and RAM history from sysstat. Short spikes between samples can be missed. Network counters are cumulative since boot or interface reset and include private traffic.

Runtime files under `~/.local/share/oci-watch` include usage history, shape metadata, rendered reports and the latest billing totals by currency. Keep these files private. There is no listener or telemetry upload. Oracle metadata and signed read requests are the only runtime network dependencies.

## Timer and development

```sh
systemctl --user list-timers oci-watch.timer
systemctl --user disable --now oci-watch.timer
systemctl --user enable --now oci-watch.timer
```

A user timer runs while the user manager is active. Check `loginctl show-user "$USER" -p Linger` if you need collection after logout. To uninstall, stop and disable the timer, then remove the two oci-watch unit files from `~/.config/systemd/user` and the symlink from `~/.local/bin`. Run `systemctl --user daemon-reload`. The private state directory can be retained for history. Revoke the dedicated IAM policy and group if no longer needed.

Run offline tests with synthetic API responses from the cloned repository.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests
```

## Optional Codex skill

On the monitored VM, copy the [vm skill](skills/vm/SKILL.md) to your Codex skills directory. The installer leaves Codex untouched. This example skips the copy if a skill named vm already exists.

```sh
skills_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills_dir"
if [ ! -e "$skills_dir/vm" ]; then
  cp -R skills/vm "$skills_dir/vm"
fi
```

Use `$vm` in a new Codex session to refresh the local snapshot. Ask for a billing refresh to bypass the cache. In T3 Code the skill can display an interactive chart. Other clients can return a short text summary. Run it only in sessions where you are comfortable sharing the local machine statistics and tenancy totals.
