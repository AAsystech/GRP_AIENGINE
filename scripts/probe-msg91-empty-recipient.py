"""Owner-authorized diagnostic only: no identifier, no OTP delivery target."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grp_app.providers import MSG91Client, ProviderError
from grp_app.settings import settings

if not settings.msg91_enabled or not settings.msg91_auth_key or not settings.msg91_widget_id:
    raise SystemExit('MSG91 configuration is unavailable.')
client = MSG91Client(settings.msg91_auth_key.get_secret_value(), settings.msg91_widget_id,
                     settings.provider_timeout_seconds)
try:
    client.send('')
    print('Provider HTTP status:', client.last_http_status or 'unavailable')
    print('Provider business status: accepted without a recipient')
except ProviderError as exc:
    print('Provider HTTP status:', exc.http_status or 'unavailable')
    print('Provider business status:', exc.business_status)
    print('Provider diagnostic category:', exc.category)
    print('Provider diagnostic markers:', ','.join(exc.markers) if exc.markers else 'none')
