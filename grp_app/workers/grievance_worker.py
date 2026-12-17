from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid

from sqlalchemy import text

from grp_app.database import make_engine

logger = logging.getLogger("grp.grievance_worker")
POLL_SECONDS = 3
BATCH_SIZE = 10
STOP = threading.Event()


def worker_name() -> str:
    host = "".join(char if char.isalnum() or char in "_.-" else "-" for char in socket.gethostname())[:35]
    return f"grievance:{host}:{os.getpid()}"


def run() -> None:
    engine = make_engine()
    name = worker_name()
    try:
        while not STOP.is_set():
            correlation = uuid.uuid4()
            try:
                with engine.begin() as connection:
                    connection.execute(text("SELECT grp_api.record_grievance_worker_heartbeat(:name,'RUNNING')"),
                                       {"name": name})
                    due = connection.execute(text("SELECT * FROM grp_api.list_due_case_processing_jobs(:limit)"),
                                             {"limit": BATCH_SIZE}).mappings().all()
                from grp_app.main import process_case_processing
                for item in due:
                    if STOP.is_set():
                        break
                    process_case_processing(int(item["citizen_user_id"]), int(item["ticket_id"]))
                with engine.begin() as connection:
                    connection.execute(text("SELECT grp_api.record_grievance_worker_heartbeat(:name,'IDLE')"),
                                       {"name": name})
            except Exception:
                logger.warning("grievance_worker correlation_id=%s operation=poll category=database_or_workflow_error",
                               correlation)
                time.sleep(POLL_SECONDS)
                continue
            STOP.wait(POLL_SECONDS)
    finally:
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT grp_api.record_grievance_worker_heartbeat(:name,'STOPPING')"),
                                   {"name": name})
        except Exception:
            logger.warning("grievance_worker operation=shutdown category=heartbeat_unavailable")
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        run()
    except KeyboardInterrupt:
        STOP.set()
