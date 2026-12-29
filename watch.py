#!/usr/bin/python3
"""Local VM telemetry. Oracle billing is optional and separate from host counters."""

import argparse
import calendar
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parent


def save(name, text):
    with tempfile.NamedTemporaryFile("w", dir=".", delete=False) as f:
        f.write(text)
    os.replace(f.name, name)


def read(p):
    return Path(p).read_text().strip()


def metadata():
    def get(field):
        req = urllib.request.Request(
            "http://169.254.169.254/opc/v2/instance/" + field,
            headers={"Authorization": "Bearer Oracle"},
        )
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            req, timeout=2
        ) as resp:
            return resp.read().decode().strip()

    try:
        obj = {
            "shape": get("shape"),
            "region": get("canonicalRegionName"),
            "cpu": float(get("shapeConfig/ocpus")),
            "ram": float(get("shapeConfig/memoryInGBs")),
            "created": int(get("timeCreated")) / 1000,
        }
        save("shape.json", json.dumps(obj))
        return obj, ""
    except (OSError, ValueError):
        if Path("shape.json").exists():
            return json.loads(read("shape.json")), " (cached)"
        return None, ""


def cpu():
    c = list(map(int, read("/proc/stat").splitlines()[0].split()[1:9]))
    return sum(c), c[3] + c[4]


def metrics():
    start = cpu()
    time.sleep(1)
    end = cpu()
    busy = max(0, 100 * (1 - (end[1] - start[1]) / max(end[0] - start[0], 1)))
    m = {
        line.split(":")[0]: int(line.split()[1])
        for line in read("/proc/meminfo").splitlines()
    }
    ram = m["MemTotal"] / 2**20
    used = ram - m["MemAvailable"] / 2**20
    disk = shutil.disk_usage("/")
    nics = [p for p in Path("/sys/class/net").iterdir() if (p / "device").exists()]
    net = [
        sum(int(read(p / "statistics" / key)) for p in nics) / 2**30
        for key in ["rx_bytes", "tx_bytes"]
    ]
    return busy, used, ram, disk, net


def backfill(db, ram):
    for path in sorted(Path("/var/log/sysstat").glob("sa[0-9][0-9]")):
        try:
            raw = subprocess.check_output(
                ["sadf", "-j", str(path), "--", "-u", "-r"], timeout=8
            )
            for item in json.loads(raw)["sysstat"]["hosts"][0]["statistics"]:
                t = item["timestamp"]
                if not t["utc"]:
                    continue
                ts = int(
                    datetime.fromisoformat(
                        t["date"] + "T" + t["time"] + "+00:00"
                    ).timestamp()
                )
                c = item["cpu-load"][0]
                db.execute(
                    "insert or ignore into stats values (?,?,?,?,?)",
                    (
                        ts,
                        max(0, 100 - c["idle"] - c["iowait"]),
                        max(0, ram - item["memory"]["avail"] / 2**20),
                        None,
                        "sar",
                    ),
                )
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            continue


def cost(now, force):
    path = Path("billing.json")
    try:
        data = json.loads(path.read_text())
        last = datetime.fromisoformat(data["checked"])
        ttl = 86400 if data["state"] == "reported" else 900
        fresh = (last.year, last.month) == (now.year, now.month) and 0 <= (
            now - last
        ).total_seconds() < ttl
    except (OSError, ValueError, TypeError, KeyError):
        fresh = False
    if force or not fresh:
        try:
            subprocess.run(
                ["venv/bin/python", "billing.py"],
                timeout=45,
                check=True,
                stdout=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            return "Unknown", "Billing check failed"
    data = json.loads(read(path))
    checked = datetime.fromisoformat(data["checked"])
    stamp = checked.strftime("%b %d %H:%M UTC")
    if data["state"] == "reported" and checked.strftime("%Y-%m") == now.strftime(
        "%Y-%m"
    ):
        label = " · ".join(f"{v} {k}" for k, v in data["totals"].items())
        return label, "Tenancy cost through " + str(
            data.get("through")
        ) + " · checked " + stamp
    return "Unknown", (
        "Billing access unavailable (OCI 404)"
        if data["state"].startswith("OCI 404")
        else data["state"]
    ) + " · checked " + stamp


def main():
    os.umask(0o077)
    os.chdir(root)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--billing", action="store_true", help="Refresh the tenancy cost now"
    )
    parser.add_argument("--quiet", action="store_true", help="Only write local files")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    ts = int(now.timestamp())
    busy, used, ram, disk, net = metrics()
    shape, cache = metadata()
    db = sqlite3.connect("history.sqlite3", timeout=20)
    db.execute(
        "create table if not exists stats(ts integer primary key,cpu real,ram real,disk real,source text)"
    )
    with db:
        if not db.execute("select 1 from stats limit 1").fetchone():
            backfill(db, ram)
        db.execute("delete from stats where ts<?", (ts - 30 * 86400,))
        db.execute(
            "insert or replace into stats values (?,?,?,?,?)",
            (ts, busy, used, disk.used / 2**30, "live"),
        )
    hist = [
        [t, round(c, 2), round(m, 2), round(d, 2) if d else None]
        for t, c, m, d in db.execute("select ts,cpu,ram,disk from stats order by ts")
    ]
    db.close()
    amount, detail = cost(now, args.billing)
    GiB = 2**30
    uptime = float(read("/proc/uptime").split()[0])
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_end = month.timestamp() + 86400 * calendar.monthrange(now.year, now.month)[1]
    device = os.stat("/").st_dev
    block = Path(f"/sys/dev/block/{os.major(device)}:{os.minor(device)}").resolve()
    if (block / "partition").is_file():
        block = block.parent
    physical = (
        int(read(block / "size")) * 512 / GiB if (block / "size").is_file() else None
    )
    stamp = now.strftime("%d %b %Y · %H:%M UTC")
    title = "Oracle VM"
    model = "Allocation unavailable"
    if shape:
        title = f"{shape['shape']} · {shape['region']}" + cache
        if shape["shape"] == "VM.Standard.A1.Flex":
            since = max(month.timestamp(), shape["created"])
            hours = max(0, (ts - since) / 3600)
            projected = (month_end - since) / 3600
            ocpu, gb = shape["cpu"], shape["ram"]
            price = (
                max(0, projected * ocpu - 3000) * 0.01
                + max(0, projected * gb - 18000) * 0.0015
            )
            model = (
                f"{ocpu:g} OCPUs · {gb:g} GB RAM · {now:%B} allocation estimate\n"
                f"{hours * ocpu:,.0f} OCPU-hours · {hours * gb:,.0f} GB-hours so far\n"
                f"Month end at this size: {projected * ocpu:,.0f} OCPU-hours · {projected * gb:,.0f} GB-hours\n"
                f"Compute only, if sole A1 on PAYG: ${price:,.2f} projected. Assumes continuous operation at today's size since creation or month start, whichever was later. Excludes disk, networking and other resources.\n"
                "Oracle publishes 1,500 OCPU-hours / 9,000 GB-hours for Always Free and 3,000 / 18,000 on its USD pay-as-you-go rate card. Your plan and shared usage are unverified."
            )
    cards = [
        ["CPU", f"{busy:.1f}%", f"{os.cpu_count()} CPUs · 1 s sample", busy],
        ["RAM", f"{used:.1f} GiB", f"{ram - used:.1f} GiB available", 100 * used / ram],
        [
            "Root disk",
            f"{disk.used / GiB:.1f} GiB",
            f"{disk.free / GiB:.1f} GiB free",
            100 * disk.used / disk.total,
        ],
    ]
    netlabel = f"{net[0]:.2f} GiB in · {net[1]:.2f} GiB out"
    boot = f"{uptime / 86400:.1f} days up"
    capacity = (
        f"{physical:g} GiB disk allocated" if physical else "Disk allocation unknown"
    )
    url = "https://cloud.oracle.com/account-management/cost-analysis"
    lines = [
        title + "  /  " + stamp,
        "",
        "OCI cost this month: " + amount,
        detail,
        url,
        "",
    ]
    lines.extend([f"{name}: {value}  ({note})" for name, value, note, pct in cards])
    lines.extend(
        [
            capacity,
            netlabel + " since boot · " + boot,
            "",
            model,
            "",
            "Historical data: "
            + str(len(hist))
            + " samples since "
            + datetime.fromtimestamp(hist[0][0], timezone.utc).strftime(
                "%d %b %H:%M UTC"
            ),
        ]
    )
    summary = "\n".join(lines) + "\n"
    save("status.txt", summary)
    details = {
        "title": title,
        "stamp": stamp,
        "cards": cards,
        "hist": hist,
        "ram": ram,
        "amount": amount,
        "detail": detail,
        "net": netlabel,
        "boot": boot,
        "capacity": capacity,
        "model": model.splitlines(),
        "url": url,
        "ts": ts,
        "total": disk.total / GiB,
    }
    save(
        "dashboard.html",
        read("page.html").replace(
            "DATA_HERE", json.dumps(details, ensure_ascii=False).replace("<", r"\u003c")
        ),
    )
    if not args.quiet:
        print(summary, end="")


if __name__ == "__main__":
    main()
