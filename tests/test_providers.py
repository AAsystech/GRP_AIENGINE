import pytest

from grp_app.providers.msg91 import provider_error_category, provider_error_markers


@pytest.mark.parametrize(
    ("message", "category"),
    [
        ("Invalid Widget ID", "widget_id_invalid"),
        ("Widget not found", "widget_not_found"),
        ("Widget is disabled", "widget_disabled"),
        ("Widget is not allowed", "widget_request_not_allowed"),
        ("Invalid Widget Captcha Token", "captcha_configuration"),
        ("AuthenticationFailure", "authentication"),
    ],
)
def test_provider_error_categories_are_fixed_and_specific(message, category):
    assert provider_error_category({"message": message}) == category


def test_provider_markers_never_include_provider_values():
    markers = provider_error_markers(
        {
            "message": "Widget not enabled for secret@example.invalid +919876543210 otp 123456 secretToken"
        }
    )
    assert markers == ("enabled", "not", "widget")
