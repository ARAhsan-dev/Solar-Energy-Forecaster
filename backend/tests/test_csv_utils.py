"""Tests for uploaded-CSV parsing and validation."""

from __future__ import annotations

import datetime as dt

import pytest

from app.csv_utils import CSVValidationError, parse_generation_csv


def test_parses_simple_csv() -> None:
    parsed = parse_generation_csv(b"date,kwh\n2025-01-02,12.5\n2025-01-01,10\n")
    assert list(parsed.frame.index) == [dt.date(2025, 1, 1), dt.date(2025, 1, 2)]  # sorted
    assert parsed.frame["actual_kwh"].tolist() == [10.0, 12.5]
    assert parsed.warnings == []


def test_accepts_aliases_bom_and_whitespace() -> None:
    parsed = parse_generation_csv("﻿Date , Energy (kWh)\n 2025-03-01 , 7.25 \n".encode())
    assert parsed.frame["actual_kwh"].iloc[0] == 7.25


def test_semicolon_with_decimal_comma() -> None:
    parsed = parse_generation_csv(b"date;kwh\n2025-03-01;12,5\n2025-03-02;9,75\n")
    assert parsed.frame["actual_kwh"].tolist() == [12.5, 9.75]


def test_day_first_dates() -> None:
    parsed = parse_generation_csv(b"date,kwh\n31/12/2025,10\n15/12/2025,11\n")
    assert parsed.start == dt.date(2025, 12, 15)
    assert parsed.end == dt.date(2025, 12, 31)


def test_intraday_rows_are_summed() -> None:
    parsed = parse_generation_csv(
        b"timestamp,kwh\n2025-05-01 10:00,1.5\n2025-05-01 11:00,2.0\n2025-05-02 10:00,1.0\n"
    )
    assert parsed.frame["actual_kwh"].tolist() == [3.5, 1.0]
    assert any("summed" in w for w in parsed.warnings)


def test_missing_column_has_clear_message() -> None:
    with pytest.raises(CSVValidationError, match="Missing required column\\(s\\): kwh"):
        parse_generation_csv(b"date,power\n2025-01-01,1\n")


def test_bad_rows_report_row_numbers() -> None:
    with pytest.raises(CSVValidationError) as info:
        parse_generation_csv(b"date,kwh\n2025-01-01,10\nnot-a-date,5\n2025-01-03,abc\n2025-01-04,-3\n")
    errors = " | ".join(info.value.errors)
    assert "Row 3: invalid date" in errors
    assert "Row 4: kWh value 'abc'" in errors
    assert "Row 5: negative kWh" in errors


def test_duplicate_dates_rejected() -> None:
    with pytest.raises(CSVValidationError, match="Duplicate dates"):
        parse_generation_csv(b"date,kwh\n2025-01-01,10\n2025-01-01,11\n")


@pytest.mark.parametrize("content", [b"", b"   \n", b"date,kwh\n"])
def test_empty_files_rejected(content: bytes) -> None:
    with pytest.raises(CSVValidationError):
        parse_generation_csv(content)


def test_future_dates_ignored_with_warning() -> None:
    future = (dt.date.today() + dt.timedelta(days=10)).isoformat()
    parsed = parse_generation_csv(f"date,kwh\n2025-01-01,10\n{future},11\n".encode())
    assert len(parsed.frame) == 1
    assert any("future" in w for w in parsed.warnings)


def test_row_limit() -> None:
    rows = "\n".join(f"2020-01-{d:02d},1" for d in range(1, 11))
    with pytest.raises(CSVValidationError, match="Too many rows"):
        parse_generation_csv(f"date,kwh\n{rows}\n".encode(), max_rows=5)


def test_sample_upload_file_parses(sample_upload_bytes: bytes) -> None:
    parsed = parse_generation_csv(sample_upload_bytes)
    assert len(parsed.frame) == 61
    assert parsed.start == dt.date(2025, 10, 1)
