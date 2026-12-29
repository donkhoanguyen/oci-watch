"""Offline checks. No OCI account, metadata requests or host snapshots required."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import billing
import watch

NOW = datetime(2026, 5, 1, 0, 15, tzinfo=timezone.utc)


def page(amounts, token=None):
    rows = [
        SimpleNamespace(computed_amount=amount, currency=unit, time_usage_started=NOW)
        for amount, unit in amounts
    ]
    return SimpleNamespace(data=SimpleNamespace(items=rows), next_page=token)


class BillingTests(unittest.TestCase):
    def test_all_pages_currencies_and_adjustments(self):
        api = Mock()
        api.request_summarized_usages.side_effect = [
            page([(0.1, "USD"), (1, "EUR")], "second"),
            page([(0.2, "USD"), (-0.05, "USD"), (0.0001, "EUR")]),
        ]
        result = billing.summarize(api, "query")
        api.request_summarized_usages.assert_called_with("query", page="second")
        self.assertEqual(result["totals"], {"USD": "0.25", "EUR": "1.0001"})
        self.assertEqual(result["through"], "2026-05-01")

    def test_zero_is_different_from_missing(self):
        api = Mock()
        for rows, expected in [
            ([], "no data"),
            ([(0, "USD")], "reported"),
            ([(None, "USD")], "Incomplete billing data"),
        ]:
            api.request_summarized_usages.return_value = page(rows)
            self.assertEqual(billing.summarize(api, None)["state"], expected)

    def test_repeated_page_does_not_double_count(self):
        api = Mock()
        api.request_summarized_usages.side_effect = [
            page([(1, "USD")], "a"),
            page([(1, "USD")], "a"),
        ]
        self.assertEqual(billing.summarize(api, None)["state"], "Repeated billing page")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)

    def test_month_rollover_never_presents_old_total(self):
        Path("billing.json").write_text(
            json.dumps(
                {
                    "checked": (NOW - timedelta(minutes=30)).isoformat(),
                    "state": "reported",
                    "totals": {"USD": "5.60"},
                    "through": "2026-04-30",
                }
            )
        )
        with patch("watch.subprocess.run", side_effect=OSError) as run:
            self.assertEqual(watch.cost(NOW, False)[0], "Unknown")
            run.assert_called_once()

    def test_refresh_interval_after_permission_denied(self):
        Path("billing.json").write_text(
            json.dumps({"checked": NOW.isoformat(), "state": "OCI 404"})
        )
        with patch("watch.subprocess.run", side_effect=OSError) as run:
            self.assertEqual(watch.cost(NOW, False)[0], "Unknown")
            run.assert_not_called()
            watch.cost(NOW + timedelta(minutes=16), False)
            run.assert_called_once()

    def test_dashboard_and_report_agree(self):
        Path("page.html").write_text((watch.root / "page.html").read_text())
        self.addCleanup(os.umask, os.umask(0o077))
        with (
            patch("watch.root", Path.cwd()),
            patch("watch.backfill"),
            patch("watch.metadata", return_value=(None, "")),
            patch("watch.cost", return_value=("0.00 USD", "Reported")),
            patch(
                "watch.metrics",
                return_value=(
                    5,
                    2,
                    8,
                    SimpleNamespace(total=100, used=30, free=70),
                    (1, 2),
                ),
            ),
            patch("sys.argv", ["oci-watch", "--quiet"]),
        ):
            watch.main()
        html = Path("dashboard.html").read_text()
        self.assertNotIn("DATA_HERE", html)
        self.assertIn("0.00 USD", html)
        self.assertIn("0.00 USD", Path("status.txt").read_text())
        self.assertEqual(Path("dashboard.html").stat().st_mode & 0o077, 0)
