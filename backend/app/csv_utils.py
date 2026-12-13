"""Parsing and validation of user-uploaded generation CSVs (``date, kwh``)."""

from __future__ import annotations

import csv
import datetime as dt
import io
from dataclasses import dataclass, field

import pandas as pd

DATE_ALIASES = ("date", "day", "datetime", "timestamp", "time")
KWH_ALIASES = ("kwh", "energy_kwh", "generation_kwh", "daily_kwh", "yield_kwh", "generation", "energy", "production")
MAX_ERRORS_LISTED = 8


class CSVValidationError(ValueError):
    """The uploaded file is not a usable generation CSV. ``errors`` lists row-level problems."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or []


@dataclass
class ParsedGeneration:
    """Daily generation indexed by ``datetime.date`` (column ``actual_kwh``) plus warnings."""

    frame: pd.DataFrame
    warnings: list[str] = field(default_factory=list)

    @property
    def start(self) -> dt.date:
        return self.frame.index[0]

    @property
    def end(self) -> dt.date:
        return self.frame.index[-1]


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CSVValidationError("Could not read the file: it does not look like a text CSV.")


def _find_column(columns: list[str], aliases: tuple[str, ...]) -> str | None:
    normalised = {c.strip().lower().replace(" ", "_").replace("(", "").replace(")", ""): c for c in columns}
    for alias in aliases:
        if alias in normalised:
            return normalised[alias]
    return None


def _parse_dates(values: pd.Series) -> pd.Series:
    """Parse dates, trying ISO first and then day-first (common in Pakistan: 31/12/2025)."""
    iso = pd.to_datetime(values, errors="coerce", format="ISO8601")
    if iso.notna().all():
        return iso
    dayfirst = pd.to_datetime(values, errors="coerce", dayfirst=True, format="mixed")
    return dayfirst if dayfirst.notna().sum() >= iso.notna().sum() else iso


def parse_generation_csv(content: bytes, max_rows: int = 3700) -> ParsedGeneration:
    """Parse an uploaded CSV of daily (or intraday) generation.

    Accepts a ``date`` column (aliases: day, datetime, timestamp) and a ``kwh`` column
    (aliases: energy_kwh, generation, …), comma/semicolon/tab separated. Intraday rows are
    summed per day.

    Raises:
        CSVValidationError: with a human-readable message and row-level errors.
    """
    if not content or not content.strip():
        raise CSVValidationError("The uploaded file is empty.")
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        sep = dialect.delimiter
    except csv.Error:
        sep = ","
    try:
        raw = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, skip_blank_lines=True)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise CSVValidationError(f"Could not parse the CSV: {exc}") from exc

    if raw.empty:
        raise CSVValidationError("The CSV has a header but no data rows.")
    date_col = _find_column(list(raw.columns), DATE_ALIASES)
    kwh_col = _find_column(list(raw.columns), KWH_ALIASES)
    if date_col is None or kwh_col is None:
        missing = [name for name, col in (("date", date_col), ("kwh", kwh_col)) if col is None]
        raise CSVValidationError(
            f"Missing required column(s): {', '.join(missing)}. "
            f"Expected a header like 'date,kwh'; found: {', '.join(map(str, raw.columns))}."
        )
    if len(raw) > max_rows:
        raise CSVValidationError(f"Too many rows ({len(raw)}); the limit is {max_rows}.")

    dates = _parse_dates(raw[date_col].str.strip())
    # With ';' separators a comma is a decimal mark (12,5); otherwise a thousands separator.
    replacement = "." if sep == ";" else ""
    kwh = pd.to_numeric(raw[kwh_col].str.strip().str.replace(",", replacement, regex=False), errors="coerce")

    errors: list[str] = []
    for i in raw.index[dates.isna()]:
        errors.append(f"Row {i + 2}: invalid date '{raw.at[i, date_col]}'")
    for i in raw.index[kwh.isna()]:
        errors.append(f"Row {i + 2}: kWh value '{raw.at[i, kwh_col]}' is not a number")
    for i in raw.index[kwh < 0]:
        errors.append(f"Row {i + 2}: negative kWh value ({kwh[i]})")
    if errors:
        shown = errors[:MAX_ERRORS_LISTED]
        more = len(errors) - len(shown)
        raise CSVValidationError(
            f"{len(errors)} invalid row(s) in the CSV." + (f" Showing the first {len(shown)}." if more else ""),
            shown,
        )

    warnings: list[str] = []
    frame = pd.DataFrame({"timestamp": dates, "actual_kwh": kwh.astype(float)})
    has_times = (frame["timestamp"].dt.normalize() != frame["timestamp"]).any()
    frame["date"] = frame["timestamp"].dt.date
    if has_times:
        frame = frame.groupby("date", as_index=True)[["actual_kwh"]].sum()
        warnings.append("Detected intraday readings; they were summed into daily totals.")
    else:
        dup = frame["date"].duplicated(keep=False)
        if dup.any():
            dup_dates = sorted({d.isoformat() for d in frame.loc[dup, "date"]})
            raise CSVValidationError(
                "Duplicate dates found. Each day should appear once.",
                [f"Duplicate date: {d}" for d in dup_dates[:MAX_ERRORS_LISTED]],
            )
        frame = frame.set_index("date")[["actual_kwh"]]

    frame = frame.sort_index()
    today = dt.date.today()
    future = [d for d in frame.index if d > today]
    if future:
        frame = frame[[d <= today for d in frame.index]]
        warnings.append(f"Ignored {len(future)} row(s) dated in the future.")
    if frame.empty:
        raise CSVValidationError("No usable rows left after validation.")
    frame.index = pd.Index(frame.index, name="date")
    return ParsedGeneration(frame=frame, warnings=warnings)
