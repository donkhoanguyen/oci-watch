"""Read only month-to-date service costs. Never store credentials or resource identifiers."""

import collections
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import oci


def read(now):
    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    api = oci.usage_api.UsageapiClient(
        {"region": signer.region},
        signer=signer,
        timeout=(4, 12),
        retry_strategy=oci.retry.NoneRetryStrategy(),
    )
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    query = oci.usage_api.models.RequestSummarizedUsagesDetails(
        tenant_id=signer.tenancy_id,
        time_usage_started=day.replace(day=1),
        time_usage_ended=day + timedelta(days=1),
        granularity="DAILY",
        query_type="COST",
        group_by=["service"],
    )
    return summarize(api, query)


def summarize(api, query):
    totals = collections.defaultdict(Decimal)
    last = None
    page = None
    seen = set()
    while True:
        reply = api.request_summarized_usages(query, page=page)
        for row in reply.data.items:
            if row.computed_amount is None or not row.currency:
                return {"state": "Incomplete billing data"}
            totals[row.currency] += Decimal(str(row.computed_amount))
            if row.time_usage_started:
                last = max(last or row.time_usage_started, row.time_usage_started)
        page = reply.next_page
        if not page:
            break
        if page in seen:
            return {"state": "Repeated billing page"}
        seen.add(page)
    return {
        "state": "reported" if totals else "no data",
        "totals": {
            k: format(v, ".2f") if v == v.quantize(Decimal("0.01")) else format(v, "f")
            for k, v in totals.items()
        },
        "through": str(last.date()) if last else None,
    }


if __name__ == "__main__":
    os.umask(0o077)
    now = datetime.now(timezone.utc)
    try:
        report = read(now)
    except oci.exceptions.ServiceError as exc:
        report = {"state": "OCI " + str(exc.status) + " " + str(exc.code)}
    except Exception as exc:  # noqa: BLE001 - never write raw SDK error text to the snapshot
        report = {"state": "Unavailable (" + type(exc).__name__ + ")"}
    report["checked"] = now.isoformat()
    p = Path(__file__).with_name("billing.json")
    with tempfile.NamedTemporaryFile("w", dir=p.parent, delete=False) as out:
        json.dump(report, out)
    os.replace(out.name, p)
    print(report)
