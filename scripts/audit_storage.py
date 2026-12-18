"""Report possible old unreferenced files; never delete or print file paths."""

import asyncio
import selectors
import sys

from grp_app.config import AppConfig
from grp_app.db.connection import create_pool
from grp_app.storage.local import LocalStorage


async def audit() -> None:
    candidates = await asyncio.to_thread(LocalStorage().old_file_candidates)
    pool = create_pool(AppConfig().psycopg_database_url)
    await pool.open()
    try:
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT DISTINCT file_url FROM grp.ticket_attachments WHERE file_url = ANY(%s)",
                (candidates,),
            )
            referenced = {row["file_url"] for row in await cur.fetchall()}
        print(f"Old generated files inspected: {len(candidates)}")
        print(f"Without a current database reference: {len(set(candidates) - referenced)}")
        print("These are candidates only; no files were removed.")
    finally:
        await pool.close()


if __name__ == "__main__":
    try:
        if sys.platform == "win32":
            asyncio.run(
                audit(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
            )
        else:
            asyncio.run(audit())
    except Exception:
        print("Storage audit unavailable", file=sys.stderr)
        sys.exit(1)
