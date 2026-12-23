from datetime import datetime, timezone
from unittest.mock import patch

from postoffice.dates import as_datetime, format_datestamp


def test_as_datetime_keeps_datetime_instances_unchanged():
    value = datetime(2026, 12, 22, 12, 30, tzinfo=timezone.utc)
    assert as_datetime(value) is value


def test_as_datetime_parses_claim_timestamp_as_utc():
    value = as_datetime("20261222T123000Z")
    assert value == datetime(2026, 12, 22, 12, 30, tzinfo=timezone.utc)


def test_as_datetime_parses_rfc_email_date():
    value = as_datetime("Mon, 22 Dec 2025 11:30:00 +0000")
    assert value == datetime(2025, 12, 22, 11, 30, tzinfo=timezone.utc)


def test_invalid_date_is_not_formatted_as_current_time():
    assert as_datetime("not a date") is None
    assert format_datestamp("not a date") == ""


def test_format_datestamp_passes_a_datetime_to_bbsengine():
    expected = datetime(2026, 12, 22, 12, 30, tzinfo=timezone.utc)
    with patch("postoffice.dates.util.datestamp", return_value="formatted") as stamp:
        assert format_datestamp("20261222T123000Z") == "formatted"
    argument = stamp.call_args.args[0]
    assert isinstance(argument, datetime)
    assert argument == expected
