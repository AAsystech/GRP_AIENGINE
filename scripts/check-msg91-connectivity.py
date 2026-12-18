"""Check provider DNS/TLS with an anonymous GET; never initiate an OTP."""

import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


try:
    with build_opener(NoRedirect()).open(
        Request("https://api.msg91.com/", method="GET"), timeout=10
    ) as response:
        print("MSG91 API host TLS succeeded; HTTP status:", response.status)
except HTTPError as exc:
    print("MSG91 API host TLS succeeded; HTTP status:", exc.code)
except URLError as exc:
    reason = exc.reason
    if isinstance(reason, ssl.SSLCertVerificationError):
        print("MSG91 API host TLS certificate verification failed.")
    elif isinstance(reason, socket.gaierror):
        print("MSG91 API host DNS resolution failed.")
    elif isinstance(reason, (TimeoutError, socket.timeout)):
        print("MSG91 API host connection timed out.")
    else:
        print("MSG91 API host network connection failed; category:", type(reason).__name__)
except (TimeoutError, OSError):
    print("MSG91 API host network connection failed.")
