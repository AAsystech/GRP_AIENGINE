"""Read MSG91 widget log metadata only; never print response content or secrets."""

from datetime import datetime, timedelta, timezone
import json
import base64
import hashlib
import hmac
import sys
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from dotenv import dotenv_values
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grp_app.identity_contracts import normalize_email, normalize_mobile
from grp_app.challenge_crypto import encrypt_request_id


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


env = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
key, widget = env.get("MSG91_AUTH_KEY"), env.get("MSG91_WIDGET_ID")
if not key or not widget:
    raise SystemExit("Provider configuration is incomplete.")
today = datetime.now(timezone.utc).date()
params = urlencode(
    {
        "startDate": (today - timedelta(days=1)).isoformat(),
        "endDate": today.isoformat(),
        "widgetId": widget,
    }
)
request = Request(
    "https://control.msg91.com/api/v5/report/logs/p/widget?" + params,
    headers={"authkey": key, "accept": "application/json"},
    method="GET",
)
try:
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        print("Widget log HTTP status:", response.status)
        body = json.loads(response.read(1_000_001))
    if isinstance(body, dict):
        marker = body.get("type") or body.get("status")
        print(
            "Widget log business status:",
            marker if marker in ("success", "error", "failed") else "unspecified",
        )
        print(
            "Response list counts:",
            {k: len(body[k]) for k in ("data", "results", "logs") if isinstance(body.get(k), list)},
        )
        known = {
            "status",
            "type",
            "code",
            "message",
            "error",
            "deliveryStatus",
            "delivery_status",
            "createdAt",
            "created_at",
            "timestamp",
            "date",
            "time",
            "channel",
            "requestId",
            "reqId",
            "widgetId",
            "logs",
            "data",
            "response",
            "result",
            "success",
            "requestDate",
            "requestedAt",
            "dateTime",
            "createdOn",
            "statusCode",
            "failureReason",
            "verificationStatus",
            "sendStatus",
            "sentAt",
            "otpStatus",
            "deliveryTime",
            "identifier",
            "mobile",
            "email",
            "verified",
            "attempts",
            "verifyStatus",
            "providerId",
            "requestTime",
            "otpSent",
            "requestStatus",
            "retryCount",
            "retryChannel",
            "primaryChannel",
            "errorCode",
            "request_ip",
            "ip",
            "responseCode",
            "refId",
            "channelId",
            "sent",
            "isVerified",
            "lastActivity",
            "widgetName",
            "uniqueId",
            "requestAt",
            "sentTime",
            "requestTimestamp",
            "generatedAt",
        }
        db = dotenv_values(Path(__file__).resolve().parents[2] / "GRP_DB" / ".env")
        if db.get("POSTGRES_HOST_PORT") != "55435" or db.get("POSTGRES_DB") != "grp_dev":
            raise SystemExit("Unexpected local database configuration.")
        with psycopg.connect(
            host="127.0.0.1",
            port=55435,
            dbname="grp_dev",
            user="grp_app",
            password=db["APP_DB_PASSWORD"],
            options="-c default_transaction_read_only=on",
        ) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT contact_hmac,created_at FROM grp.auth_challenges WHERE state='UNCERTAIN' AND created_at>now()-interval '24 hours'"
                )
                local_challenges = [(bytes(row[0]), row[1]) for row in cur.fetchall()]
                local_hmacs = [item[0] for item in local_challenges]
        binding_key = base64.b64decode(
            env["IDENTITY_BINDING_HMAC_KEY"], altchars=b"-_", validate=True
        )

        def string_values(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for child in value.values():
                    yield from string_values(child)
            elif isinstance(value, list):
                for child in value:
                    yield from string_values(child)

        matched_records = []
        for record in body.get("data", []) if isinstance(body.get("data"), list) else []:
            for value in string_values(record):
                try:
                    contact = (
                        normalize_email(value)
                        if "@" in value
                        else normalize_mobile(value if value.startswith("+") else "+" + value)
                    )
                except ValueError:
                    continue
                digest = hmac.digest(
                    binding_key, f"grp-rate-v1\0CONTACT\0{contact}".encode(), hashlib.sha256
                )
                if any(hmac.compare_digest(digest, item) for item in local_hmacs):
                    matched_records.append(record)
                    break
        matched = bool(matched_records)
        print("Provider log recipient matches an uncertain local challenge:", matched)
        for record in body.get("data", []) if isinstance(body.get("data"), list) else []:
            if isinstance(record, dict):
                print("Recognized log fields:", sorted(set(record) & known))
                categories = {
                    category: sum(category in str(key).lower() for key in record)
                    for category in (
                        "status",
                        "time",
                        "date",
                        "error",
                        "fail",
                        "response",
                        "send",
                        "deliver",
                        "channel",
                    )
                }
                print(
                    "Other diagnostic field categories:", {k: v for k, v in categories.items() if v}
                )
                for name in ("status", "type", "deliveryStatus", "delivery_status", "channel"):
                    value = record.get(name)
                    if isinstance(value, str) and value.lower() in {
                        "success",
                        "error",
                        "failed",
                        "failure",
                        "sent",
                        "delivered",
                        "pending",
                        "sms",
                        "email",
                        "undelivered",
                    }:
                        print("Log", name, "category:", value.lower())
        if len(matched_records) == 1 and isinstance(matched_records[0], dict):
            print(
                "Matched log uses configured widget:", matched_records[0].get("widgetId") == widget
            )
            logged_at = matched_records[0].get("requestTime")
            if isinstance(logged_at, str):
                try:
                    moment = datetime.fromisoformat(logged_at.replace("Z", "+00:00"))
                    if moment.tzinfo is not None and local_challenges:
                        closest = min(
                            abs((moment - created).total_seconds())
                            for _, created in local_challenges
                        )
                        print(
                            "Provider record time within two minutes of an uncertain challenge:",
                            closest < 120,
                        )
                    elif local_challenges:
                        # Provider omitted an offset. Compare both UTC and India
                        # time as possibilities, never assert either interpretation.
                        offsets = (timezone.utc, timezone(timedelta(hours=5, minutes=30)))
                        closest = min(
                            abs((moment.replace(tzinfo=offset) - created).total_seconds())
                            for offset in offsets
                            for _, created in local_challenges
                        )
                        print(
                            "Provider time within two minutes under UTC or India-time interpretation:",
                            closest < 120,
                        )
                    else:
                        print("Provider record timing correlation: no local challenge")
                except ValueError:
                    print("Provider record timing correlation: timestamp format unavailable")
            provider_identifier = matched_records[0].get("identifier")
            if isinstance(provider_identifier, str):
                try:
                    normalized = normalize_mobile(
                        provider_identifier
                        if provider_identifier.startswith("+")
                        else "+" + provider_identifier
                    )
                    print(
                        "Matched identifier format: international mobile; country:",
                        "India"
                        if normalized.startswith("+91") and len(normalized) == 13
                        else "US/Canada"
                        if normalized.startswith("+1") and len(normalized) == 12
                        else "other",
                    )
                except ValueError:
                    print("Matched identifier format: not an international mobile")
            if isinstance(matched_records[0].get("verified"), bool):
                print("Provider log records OTP verified:", matched_records[0]["verified"])
            request_id = matched_records[0].get("requestId")
            if isinstance(request_id, str) and request_id:
                encryption_key = base64.b64decode(
                    env["IDENTITY_CHALLENGE_ENCRYPTION_KEY"], altchars=b"-_", validate=True
                )
                encrypted = encrypt_request_id(encryption_key, uuid.uuid4(), "REGISTER", request_id)
                print("Provider log request identifier can be encrypted:", bool(encrypted))
                query = urlencode(
                    {
                        "startDate": (today - timedelta(days=1)).isoformat(),
                        "endDate": today.isoformat(),
                        "requestId": request_id,
                        "fields": "requestDate,status,deliveryDate,deliveryTime,requestId,failureReason,statusCode",
                    }
                )
                sms_request = Request(
                    "https://control.msg91.com/api/v5/report/logs/p/sms?" + query,
                    data=b"{}",
                    headers={
                        "authkey": key,
                        "accept": "application/json",
                        "content-type": "application/json",
                    },
                    method="POST",
                )
                try:
                    with build_opener(NoRedirect()).open(sms_request, timeout=15) as response:
                        sms = json.loads(response.read(1_000_001))
                        print("Matching SMS report HTTP status:", response.status)
                    records = sms.get("data") if isinstance(sms, dict) else None
                    if isinstance(records, list):
                        print("Matching SMS report record count:", len(records))
                        for item in records:
                            if isinstance(item, dict):
                                for name in ("status", "statusCode"):
                                    value = item.get(name)
                                    if isinstance(value, (int, str)) and str(value).lower() in {
                                        "sent",
                                        "delivered",
                                        "failed",
                                        "rejected",
                                        "pending",
                                        "undelivered",
                                        "0",
                                        "1",
                                        "2",
                                        "3",
                                        "4",
                                        "5",
                                        "6",
                                    }:
                                        print("Matching SMS", name, "category:", str(value).lower())
                                if item.get("failureReason"):
                                    print(
                                        "Matching SMS report has a failure reason (content withheld)."
                                    )
                except HTTPError as exc:
                    print("Matching SMS report HTTP status:", exc.code)
                except (URLError, TimeoutError, OSError, ValueError):
                    print("Matching SMS report unavailable.")
                # Widget and SMS request identifiers need not be identical. Read
                # only report fields needed to compare recipients in memory.
                query = urlencode(
                    {
                        "startDate": (today - timedelta(days=1)).isoformat(),
                        "endDate": today.isoformat(),
                        "fields": "requestDate,status,telNum,failureReason,statusCode",
                    }
                )
                report_request = Request(
                    "https://control.msg91.com/api/v5/report/logs/p/sms?" + query,
                    data=b"{}",
                    headers={
                        "authkey": key,
                        "accept": "application/json",
                        "content-type": "application/json",
                    },
                    method="POST",
                )
                try:
                    with build_opener(NoRedirect()).open(report_request, timeout=15) as response:
                        report = json.loads(response.read(1_000_001))
                    matches = []
                    for item in (
                        report.get("data", [])
                        if isinstance(report, dict) and isinstance(report.get("data"), list)
                        else []
                    ):
                        number = item.get("telNum") if isinstance(item, dict) else None
                        if not isinstance(number, str):
                            continue
                        try:
                            contact = normalize_mobile(
                                number if number.startswith("+") else "+" + number
                            )
                        except ValueError:
                            continue
                        digest = hmac.digest(
                            binding_key, f"grp-rate-v1\0CONTACT\0{contact}".encode(), hashlib.sha256
                        )
                        if any(hmac.compare_digest(digest, item_hmac) for item_hmac in local_hmacs):
                            matches.append(item)
                    print(
                        "SMS report records matching uncertain challenge recipients:", len(matches)
                    )
                    for item in matches:
                        value = str(item.get("status", "")).lower()
                        if value in {
                            "sent",
                            "delivered",
                            "failed",
                            "rejected",
                            "pending",
                            "undelivered",
                        }:
                            print("Matched SMS delivery category:", value)
                        if item.get("failureReason"):
                            print("Matched SMS has a failure reason (content withheld).")
                except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                    print("Recipient-correlated SMS report unavailable.")
    elif isinstance(body, list):
        print("Response record count:", len(body))
    else:
        print("Widget log response shape: unexpected")
except HTTPError as exc:
    print("Widget log HTTP status:", exc.code)
except (URLError, TimeoutError, OSError, ValueError):
    print("Widget log request failed at network or response parsing stage.")
