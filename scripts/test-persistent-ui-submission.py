"""Run one synthetic authenticated citizen browser submission against local grp_dev.

The test uses the real UI, running FastAPI service and persistent PostgreSQL.
Only OTP delivery is replaced in this test harness; the short-lived session is
revoked at the end. No MSG91 or OpenRouter request is made.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import dotenv_values
from sqlalchemy import URL, create_engine, text
from fastapi.testclient import TestClient
import grp_app.main as main
from grp_app.citizen_identity import CitizenIdentity
from grp_app.identity_contracts import session_digest
from grp_app.settings import settings


if main.engine.url.host not in {'127.0.0.1', 'localhost'} or main.engine.url.port != 55435 or main.engine.url.database != 'grp_dev':
    raise SystemExit('Refusing to run: the configured backend is not local 127.0.0.1:55435/grp_dev.')
if not settings.identity_enabled:
    raise SystemExit('Refusing to run: local identity must be enabled before this test.')
if 'http://localhost:8081' not in {value.strip() for value in settings.cors_allowed_origins.split(',')}:
    raise SystemExit('Refusing to run: the current Expo origin is not allowed by the local API.')

db_env = dotenv_values(Path(__file__).resolve().parents[1] / '..' / 'GRP_DB' / '.env')
admin_url = URL.create('postgresql+psycopg', username=db_env.get('POSTGRES_ADMIN_USER'),
    password=db_env.get('POSTGRES_ADMIN_PASSWORD'), host='127.0.0.1', port=55435, database='grp_dev')
admin_engine = create_engine(admin_url, pool_pre_ping=True, connect_args={'connect_timeout': 2})
synthetic_png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j9z0AAAAASUVORK5CYII=')

with admin_engine.connect() as connection:
    areas = connection.execute(text('''SELECT state.country_id,state.area_id AS state_id,
        district.area_id AS district_id,subdistrict.area_id AS subdistrict_id,
        localbody.area_id AS localbody_id,village.area_id AS village_id
      FROM grp.geo_areas village
      JOIN grp.geo_areas localbody ON localbody.area_id=village.parent_area_id
      JOIN grp.geo_areas subdistrict ON subdistrict.area_id=localbody.parent_area_id
      JOIN grp.geo_areas district ON district.area_id=subdistrict.parent_area_id
      JOIN grp.geo_areas state ON state.area_id=district.parent_area_id
      JOIN grp.countries country ON country.country_id=state.country_id
      WHERE village.area_kind='VILLAGE' AND localbody.area_kind='LOCAL_BODY'
        AND subdistrict.area_kind='SUB_DISTRICT' AND district.area_kind='DISTRICT'
        AND state.area_kind='STATE' AND country.is_active IS TRUE
        AND country.is_service_country IS TRUE
      LIMIT 1''')).mappings().one()


class SyntheticProvider:
    """Test-only OTP provider; accepts no network requests or real messages."""
    def send(self, identifier: str) -> str:
        return 'persistent-ui-synthetic:' + identifier

    def verify(self, request_id: str, otp: str) -> str:
        if not request_id.startswith('persistent-ui-synthetic:') or otp != '123456':
            raise ValueError('synthetic OTP rejected')
        return request_id

    def verify_access_token(self, token: str, expected_identifier: str) -> None:
        expected = expected_identifier[1:] if expected_identifier.startswith('+') else expected_identifier
        if token != 'persistent-ui-synthetic:' + expected:
            raise ValueError('synthetic contact binding rejected')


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


identity = CitizenIdentity(main.engine, SyntheticProvider(),
    decode_key(settings.identity_challenge_encryption_key),
    decode_key(settings.identity_binding_hmac_key),
    decode_key(settings.identity_session_hmac_key))
main.identity_service = lambda: identity

marker = 'PERSIST-' + uuid.uuid4().hex[:16].upper()
phone_suffix = uuid.uuid4().int % 100
profile = {
    'first_name': 'Synthetic', 'last_name': 'Browser',
    # Reserved US 555-01xx test numbers. This provider stub never sends them.
    'mobile': f'+120255501{phone_suffix:02d}', 'email': None,
    'country_id': int(areas['country_id']), 'state_area_id': int(areas['state_id']),
    'district_area_id': int(areas['district_id']), 'sub_district_area_id': int(areas['subdistrict_id']),
    'local_body_area_id': int(areas['localbody_id']), 'city_area_id': int(areas['village_id']),
    'address_line1': 'Synthetic browser acceptance address', 'address_line2': None,
    'postal_code': '500001', 'language': 'en',
}
session_token: str | None = None
registered_user_id: int | None = None

try:
    with TestClient(main.app, base_url='http://localhost') as client:
        started = client.post('/api/v1/identity/registration/challenges', json=profile)
        if started.status_code != 200:
            raise SystemExit(f'Synthetic registration challenge failed with HTTP {started.status_code}.')
        registration = client.post('/api/v1/identity/registration/verify', json={
            'challenge_id': started.json()['challenge_id'], 'profile': profile, 'otp': '123456'})
        if registration.status_code != 200 or registration.json() != {'status': 'registered', 'next_step': 'sign_in'}:
            raise SystemExit(f'Synthetic registration failed with HTTP {registration.status_code}.')
        if client.get('/api/v1/identity/me').status_code != 401 or 'grp_session' in client.cookies:
            raise SystemExit('Registration unexpectedly issued a login session.')

        login_started = client.post('/api/v1/identity/login/challenges', json={'contact': profile['mobile']})
        if login_started.status_code != 200:
            raise SystemExit(f'Synthetic separate sign-in challenge failed with HTTP {login_started.status_code}.')
        login = client.post('/api/v1/identity/login/verify', json={
            'challenge_id': login_started.json()['challenge_id'], 'contact': profile['mobile'], 'otp': '123456'})
        if login.status_code != 200 or login.json().get('landing') != 'citizen':
            raise SystemExit(f'Synthetic separate sign-in failed with HTTP {login.status_code}.')
        session_token = client.cookies.get('grp_session')
        principal = client.get('/api/v1/identity/me')
        if not session_token or principal.status_code != 200 or principal.json().get('first_name') != 'Synthetic':
            raise SystemExit('Synthetic browser session could not be established.')
        registered_user_id = int(principal.json()['user_id'])

    ui = Path(__file__).resolve().parents[2] / 'GRP_UI'
    node = shutil.which('node')
    if not node or not (ui / 'node_modules' / 'playwright' / 'cli.js').is_file():
        raise SystemExit('Refusing to run: Node.js and the installed Playwright CLI are required.')
    env = dict(__import__('os').environ)
    env.update({
        'GRP_WEB_HOST': 'localhost', 'GRP_WEB_PORT': '8081', 'GRP_API_PORT': '8000',
        'GRP_TEST_SESSION_TOKEN': session_token, 'GRP_TEST_CASE_MARKER': marker,
    })
    command = [node, 'node_modules/playwright/cli.js', 'test',
        'e2e/persistent-grievance.spec.ts', '--workers=1']
    completed = subprocess.run(command, cwd=ui, env=env, capture_output=True,
                               text=True, timeout=180, check=False)
    safe_stdout = completed.stdout.replace(session_token, '[redacted-session]')
    safe_stderr = completed.stderr.replace(session_token, '[redacted-session]')
    if safe_stdout:
        print(safe_stdout, end='')
    if safe_stderr:
        print(safe_stderr, end='', file=sys.stderr)
    if completed.returncode:
        raise SystemExit(f'Persistent browser test failed with exit code {completed.returncode}.')

    with admin_engine.connect() as connection:
        row = connection.execute(text('''SELECT t.ticket_id,t.ticket_number,t.current_status,
              s.input_mode,s.incident_area_id,s.external_ai_consent,r.state AS routing_state
            FROM grp.tickets t JOIN grp.grievance_submissions s USING(ticket_id)
            JOIN grp.grievance_routing_state r USING(ticket_id)
            WHERE t.description LIKE :prefix'''), {
                'prefix': f'SYNTHETIC UI acceptance {marker}:%'}).mappings().one_or_none()
        assert row is not None
        attachment = connection.execute(text('''SELECT a.file_name,a.file_type,b.content_bytes,b.content_sha256
            FROM grp.ticket_attachments a JOIN grp.ticket_attachment_blobs b USING(attachment_id)
            WHERE a.ticket_id=:ticket_id'''), {'ticket_id': row['ticket_id']}).mappings().one_or_none()
        migration_count = int(connection.execute(text('SELECT count(*) FROM liquibase.databasechangelog')).scalar_one())
    assert row['input_mode'] == 'TEXT' and row['incident_area_id'] is None
    assert row['external_ai_consent'] is False
    assert row['routing_state'] == 'PENDING_LOCATION'
    assert attachment is not None
    assert attachment['file_name'] == 'synthetic-proof.png' and attachment['file_type'] == 'image/png'
    assert bytes(attachment['content_bytes']) == synthetic_png
    assert bytes(attachment['content_sha256']) == hashlib.sha256(synthetic_png).digest()
    print(json.dumps({'database': 'local grp_dev', 'changesets': migration_count,
        'synthetic_citizen_registration': 'complete', 'registration_created_session': False,
        'separate_synthetic_sign_in': 'complete', 'persisted_user_id': registered_user_id,
        'synthetic_grievance_reference': row['ticket_number'], 'grievance_status': row['current_status'],
        'routing_state': row['routing_state'], 'input_mode': row['input_mode'],
        'location_unresolved': True, 'external_ai_consent': False,
        'attachment': 'synthetic PNG bytes and SHA-256 verified',
        'postgresql_row_verified': True, 'provider_calls': 0}, sort_keys=True))
finally:
    if session_token:
        try:
            identity.logout(session_token)
            digest = session_digest(session_token, identity.session_key)
            with admin_engine.connect() as connection:
                revoked = connection.execute(text('''SELECT revoked_at IS NOT NULL
                    FROM grp.auth_sessions WHERE token_digest=:digest'''), {'digest': digest}).scalar_one_or_none()
            if revoked is not True:
                raise RuntimeError('Synthetic session revocation was not persisted.')
        except Exception:
            raise SystemExit('Synthetic browser session revocation could not be confirmed.') from None
    admin_engine.dispose()
    main.engine.dispose()
