"""Verify persistent citizen tracking and public-message isolation in Playwright.

Uses the existing synthetic FZU-2 case and a test-only OTP provider. It changes
no grievance data, makes no MSG91/OpenRouter request, and revokes its session.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import dotenv_values
from sqlalchemy import URL, create_engine, text
from grp_app.citizen_identity import CitizenIdentity
from grp_app.identity_contracts import session_digest
from grp_app.settings import settings
from grp_app.database import make_engine


def decode_key(value) -> bytes:
    if value is None:
        raise SystemExit('Refusing to run: local identity keys are unavailable.')
    try:
        decoded = base64.b64decode(value.get_secret_value(), altchars=b'-_', validate=True)
    except (ValueError, base64.binascii.Error):
        raise SystemExit('Refusing to run: local identity key format is invalid.') from None
    if len(decoded) != 32:
        raise SystemExit('Refusing to run: local identity key length is invalid.')
    return decoded


class SyntheticProvider:
    def send(self, identifier: str) -> str:
        return 'persistent-citizen-synthetic:' + identifier

    def verify(self, request_id: str, otp: str) -> str:
        if not request_id.startswith('persistent-citizen-synthetic:') or otp != '123456':
            raise ValueError('synthetic OTP rejected')
        return request_id

    def verify_access_token(self, token: str, expected_identifier: str) -> None:
        expected = expected_identifier[1:] if expected_identifier.startswith('+') else expected_identifier
        if token != 'persistent-citizen-synthetic:' + expected:
            raise ValueError('synthetic contact binding rejected')


app_engine = make_engine()
if (app_engine.url.host not in {'127.0.0.1', 'localhost'} or app_engine.url.port != 55435
        or app_engine.url.database != 'grp_dev'):
    raise SystemExit('Refusing to run: backend is not configured for local 127.0.0.1:55435/grp_dev.')
if not settings.identity_enabled:
    raise SystemExit('Refusing to run: local identity is not enabled.')
if 'http://localhost:8081' not in {v.strip() for v in settings.cors_allowed_origins.split(',')}:
    raise SystemExit('Refusing to run: localhost Expo origin is not allowed by the local API.')

db_env = dotenv_values(Path(__file__).resolve().parents[1] / '..' / 'GRP_DB' / '.env')
admin_url = URL.create('postgresql+psycopg', username=db_env.get('POSTGRES_ADMIN_USER'),
    password=db_env.get('POSTGRES_ADMIN_PASSWORD'), host='127.0.0.1', port=55435, database='grp_dev')
admin_engine = create_engine(admin_url, pool_pre_ping=True, connect_args={'connect_timeout':2})
with admin_engine.connect() as connection:
    record = connection.execute(text('''SELECT u.user_id,c.normalized_value AS mobile,
          t.ticket_id,t.ticket_number,t.current_status,d.dept_name,
          EXISTS(SELECT 1 FROM grp.ticket_comments cmt WHERE cmt.ticket_id=t.ticket_id
            AND cmt.visibility='PUBLIC' AND cmt.comment_text='Synthetic public progress update.') AS has_public_update,
          EXISTS(SELECT 1 FROM grp.ticket_comments cmt WHERE cmt.ticket_id=t.ticket_id
            AND cmt.visibility='INTERNAL' AND cmt.comment_text='Synthetic internal coordination note.') AS has_internal_update
        FROM grp.tickets t JOIN grp.grievance_submissions s ON s.ticket_id=t.ticket_id
        JOIN grp.users u ON u.user_id=s.citizen_user_id
        JOIN grp.user_contacts c ON c.user_id=u.user_id AND c.channel='SMS'
          AND c.verified_at IS NOT NULL AND c.retired_at IS NULL
        JOIN grp.ticket_assignments a ON a.ticket_id=t.ticket_id AND a.unassigned_at IS NULL
        LEFT JOIN grp.departments d ON d.department_id=a.assigned_dept_id
        WHERE t.ticket_number='FZU-2' AND t.title LIKE 'SYNTHETIC GRP-011 water service %'
        ORDER BY a.assigned_at DESC LIMIT 1''')).mappings().one_or_none()
if (record is None or record['current_status'] != 'IN_PROGRESS' or record['dept_name'] != 'Rural Water Supply'
        or not record['has_public_update'] or not record['has_internal_update']):
    raise SystemExit('Refusing to run: expected synthetic citizen tracking fixture is unavailable.')

identity = CitizenIdentity(app_engine, SyntheticProvider(), decode_key(settings.identity_challenge_encryption_key),
    decode_key(settings.identity_binding_hmac_key), decode_key(settings.identity_session_hmac_key))
token: str | None = None
try:
    challenge = identity.begin('LOGIN', record['mobile'], '127.0.0.1')
    token = identity.login(challenge, record['mobile'], '123456')
    principal = identity.principal(token)
    if int(principal['user_id']) != int(record['user_id']) or principal['user_type'] != '1':
        raise SystemExit('Synthetic login did not resolve to the grievance owner.')

    ui = Path(__file__).resolve().parents[2] / 'GRP_UI'
    node = shutil.which('node')
    if not node or not (ui / 'node_modules' / 'playwright' / 'cli.js').is_file():
        raise SystemExit('Refusing to run: Node.js and the installed Playwright CLI are required.')
    env = dict(os.environ)
    env.update({'GRP_WEB_HOST':'localhost','GRP_WEB_PORT':'8081','GRP_API_PORT':'8000',
        'GRP_TEST_CITIZEN_SESSION_TOKEN':token,
        'GRP_TEST_CITIZEN_TICKET_NUMBER':str(record['ticket_number']),
        'GRP_TEST_PUBLIC_UPDATE':'Synthetic public progress update.',
        'GRP_TEST_INTERNAL_UPDATE':'Synthetic internal coordination note.'})
    result = subprocess.run([node,'node_modules/playwright/cli.js','test',
        'e2e/persistent-citizen-tracking.spec.ts','--workers=1'], cwd=ui, env=env,
        capture_output=True, text=True, timeout=150, check=False)
    stdout, stderr = result.stdout.replace(token, '[redacted-session]'), result.stderr.replace(token, '[redacted-session]')
    if stdout:
        print(stdout, end='')
    if stderr:
        print(stderr, end='', file=sys.stderr)
    if result.returncode:
        raise SystemExit(f'Synthetic citizen browser test failed with exit code {result.returncode}.')
    print(f"Persistent local database: citizen tracking and public-only messages verified for {record['ticket_number']}; provider calls=0.")
finally:
    if token:
        try:
            identity.logout(token)
            digest = session_digest(token, identity.session_key)
            with admin_engine.connect() as connection:
                revoked = connection.execute(text('''SELECT revoked_at IS NOT NULL
                    FROM grp.auth_sessions WHERE token_digest=:digest'''), {'digest':digest}).scalar_one_or_none()
            if revoked is not True:
                raise RuntimeError('Session revocation not persisted.')
        except Exception:
            raise SystemExit('Synthetic citizen session revocation could not be confirmed.') from None
    admin_engine.dispose()
    app_engine.dispose()
