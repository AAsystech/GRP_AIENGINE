"""Read-only verification of one committed synthetic audio workflow."""

import argparse
import base64
import json
import hashlib

import psycopg
from psycopg.rows import dict_row

from grp_app.config import AppConfig
from grp_app.providers.openrouter import (
    CertifiedFinding,
    GrievanceContext,
    GrievancePolicy,
)
from grp_app.storage.local import LocalStorage


def main(ticket_id):
    cfg = AppConfig()
    policy = GrievancePolicy(
        base64.b64decode(cfg.identity_binding_hmac_key.get_secret_value(), altchars=b"-_")
    )
    with psycopg.connect(cfg.psycopg_database_url, row_factory=dict_row) as conn:
        row = conn.execute(
            """SELECT t.ticket_id,t.created_by_user_id,t.raw_text,t.org_unit_id,t.department_id,t.routing_status,
                      r.run_id,r.thread_id,r.status,r.input_data,a.assigned_to_user_id,f.file_url,f.file_size
               FROM grp.tickets t JOIN grp.ai_runs r ON r.ticket_id=t.ticket_id
               JOIN grp.ticket_assignments a ON a.ticket_id=t.ticket_id AND a.unassigned_at IS NULL
               JOIN grp.ticket_attachments f ON f.ticket_id=t.ticket_id AND f.attachment_type='AUDIO'
               WHERE t.ticket_id=%s""",
            (ticket_id,),
        ).fetchone()
        if not row or row["status"] != "COMPLETED" or row["routing_status"] != "ASSIGNED":
            print("Synthetic audio verification: completed assignment unavailable")
            return 1
        audio = LocalStorage().read(row["file_url"])
        if len(audio) != row["file_size"]:
            print("Synthetic audio verification: original file does not match")
            return 1
        if row["input_data"].get("external_ai_consent") is not True:
            print("Synthetic audio verification: consent unavailable")
            return 1
        meta = row["input_data"]["transcript"]
        context = GrievanceContext(
            row["run_id"],
            row["ticket_id"],
            row["created_by_user_id"],
            "",
            hashlib.sha256(audio).hexdigest(),
            row["raw_text"],
            meta["signature"],
        )
        policy.assert_audio_allowed(context, audio)
        policy.verify_transcript(context)
        rows = conn.execute(
            "SELECT agent_name,status,model_name,output_data FROM grp.ai_agent_executions WHERE run_id=%s",
            (row["run_id"],),
        ).fetchall()
        checked = {}
        for item in rows:
            if (
                item["agent_name"] in {"geography", "routing_assignment", "grievance_intake"}
                and item["status"] == "COMPLETED"
            ):
                f = item["output_data"]["finding"]
                finding = CertifiedFinding(
                    f["agent"], f["content"], f["signature"], f.get("evidence", {})
                )
                policy.verify_finding(context, finding)
                checked[item["agent_name"]] = (
                    json.loads(finding.content),
                    finding.evidence,
                    item["model_name"],
                )
        if set(checked) != {"geography", "routing_assignment", "grievance_intake"}:
            print("Synthetic audio verification: specialist records unavailable")
            return 1
        geo, route = checked["geography"], checked["routing_assignment"]
        if not (
            geo[0]["location_id"] == row["org_unit_id"]
            and route[0]["department_id"] == row["department_id"]
            and route[0]["employee_id"] == row["assigned_to_user_id"]
            and row["org_unit_id"] in geo[1]["locations"]
            and row["department_id"] in route[1]["departments"]
            and row["assigned_to_user_id"] in route[1]["employees"]
            and all(value[2] == cfg.openrouter_reasoning_model for value in checked.values())
        ):
            print("Synthetic audio verification: specialist evidence mismatch")
            return 1
        counts = conn.execute(
            """SELECT (SELECT count(*) FROM grp.ticket_assignments WHERE ticket_id=%s AND unassigned_at IS NULL) AS assignments,
                      (SELECT count(*) FROM grp.ticket_activity WHERE ticket_id=%s AND visibility='CITIZEN') AS activities,
                      (SELECT count(*) FROM grp_audit.audit_events WHERE entity_type='TICKET' AND entity_id=%s AND action='AI_ROUTING') AS audits,
                      (SELECT count(DISTINCT checkpoint_ns) FROM langgraph.checkpoints WHERE thread_id=%s) AS namespaces""",
            (ticket_id, ticket_id, str(ticket_id), row["thread_id"]),
        ).fetchone()
        if (
            counts["assignments"] != 1
            or counts["activities"] < 2
            or counts["audits"] != 1
            or counts["namespaces"] < 4
        ):
            print("Synthetic audio verification: persistence records incomplete")
            return 1
        blobs = conn.execute(
            """SELECT blob FROM langgraph.checkpoint_blobs WHERE thread_id=%s AND blob IS NOT NULL
               UNION ALL
               SELECT blob FROM langgraph.checkpoint_writes WHERE thread_id=%s AND blob IS NOT NULL""",
            (row["thread_id"], row["thread_id"]),
        ).fetchall()
        checkpoint_json = conn.execute(
            "SELECT checkpoint::text AS checkpoint, metadata::text AS metadata "
            "FROM langgraph.checkpoints WHERE thread_id=%s",
            (row["thread_id"],),
        ).fetchall()
        encoded_audio = base64.b64encode(audio)
        if any(
            audio in bytes(item["blob"]) or encoded_audio in bytes(item["blob"]) for item in blobs
        ) or any(
            encoded_audio in (item[key] or "").encode("utf-8")
            for item in checkpoint_json
            for key in ("checkpoint", "metadata")
        ):
            print("Synthetic audio verification: audio found in checkpoint state")
            return 1
        print(
            "Synthetic audio verification: private original file, signed transcript, assignment, activity and audit verified"
        )
        print(
            "Synthetic audio verification: specialist tool evidence, reasoning model and separate checkpoint namespaces verified"
        )
        print(
            "Transcription response model identity: "
            + ("supplied" if meta.get("model") else "not supplied")
        )
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("ticket_id", type=int)
    try:
        raise SystemExit(main(parser.parse_args().ticket_id))
    except Exception:
        print("Synthetic audio verification: local verification unavailable")
        raise SystemExit(1) from None
