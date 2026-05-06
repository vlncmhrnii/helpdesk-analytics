from datetime import date, datetime
import calendar
from typing import Optional, Tuple

from pydantic import BaseModel, Field


def normalize_optional_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class PeriodRequest(BaseModel):
    period: Optional[str] = Field(default=None, description="Mode periode: daily, weekly, monthly", example="weekly")
    start_date: Optional[str] = Field(default=None, description="Tanggal mulai untuk period=daily (YYYY-MM-DD)", example="2026-04-01")
    end_date: Optional[str] = Field(default=None, description="Tanggal akhir untuk period=daily (YYYY-MM-DD)", example="2026-04-14")
    year: Optional[int] = Field(default=None, description="Tahun untuk period=weekly/monthly", example=2026)
    month: Optional[int] = Field(default=None, description="Bulan 1-12 untuk period=weekly/monthly", example=4)
    week_of_month: Optional[int] = Field(default=None, description="Minggu ke-1..4 untuk period=weekly", example=1)

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"period": "daily", "start_date": "2026-04-01", "end_date": "2026-04-07"},
                {"period": "weekly", "year": 2026, "month": 4, "week_of_month": 2},
                {"period": "monthly", "year": 2026, "month": 4},
            ]
        }
    }


def _validate_year_month(year_value: Optional[int], month_value: Optional[int]) -> Tuple[int, int]:
    if year_value is None or month_value is None:
        raise ValueError("Field 'year' dan 'month' wajib diisi")
    if year_value < 2000 or year_value > 2100:
        raise ValueError("Nilai year harus di antara 2000 sampai 2100")
    if month_value < 1 or month_value > 12:
        raise ValueError("Nilai month harus di antara 1 sampai 12")
    return year_value, month_value


def resolve_period_range(payload: PeriodRequest) -> Tuple[date, date, str]:
    """Resolve PeriodRequest into (start_date, end_date, period_label).

    Supports 'daily', 'weekly', 'monthly'. Raises ValueError for invalid inputs.
    """
    period_input = normalize_optional_text(payload.period) or "weekly"
    if period_input not in ["daily", "weekly", "monthly"]:
        raise ValueError("Nilai period hanya boleh 'daily', 'weekly', atau 'monthly'")

    today = datetime.now().date()

    if period_input == "daily":
        start_date_input = normalize_optional_text(payload.start_date)
        end_date_input = normalize_optional_text(payload.end_date)

        if not start_date_input and not end_date_input:
            return today, today, period_input

        if not start_date_input or not end_date_input:
            raise ValueError("Untuk period 'daily', field 'start_date' dan 'end_date' harus diisi bersamaan")

        try:
            parsed_start_date = datetime.strptime(start_date_input, "%Y-%m-%d").date()
            parsed_end_date = datetime.strptime(end_date_input, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("Format start_date/end_date harus YYYY-MM-DD")

        if parsed_start_date > parsed_end_date:
            raise ValueError("start_date tidak boleh lebih besar dari end_date")

        return parsed_start_date, parsed_end_date, period_input

    if period_input == "monthly":
        year_value = payload.year if payload.year is not None else today.year
        month_value = payload.month if payload.month is not None else today.month
        parsed_year, parsed_month = _validate_year_month(year_value, month_value)
        _, last_day = calendar.monthrange(parsed_year, parsed_month)
        return date(parsed_year, parsed_month, 1), date(parsed_year, parsed_month, last_day), period_input

    # weekly
    year_value = payload.year if payload.year is not None else today.year
    month_value = payload.month if payload.month is not None else today.month
    parsed_year, parsed_month = _validate_year_month(year_value, month_value)

    default_week = min(4, ((today.day - 1) // 7) + 1) if (today.year == parsed_year and today.month == parsed_month) else 1
    week_of_month = payload.week_of_month if payload.week_of_month is not None else default_week

    if week_of_month < 1 or week_of_month > 4:
        raise ValueError("Nilai week_of_month hanya boleh 1, 2, 3, atau 4")

    _, last_day = calendar.monthrange(parsed_year, parsed_month)
    start_day = 1 + ((week_of_month - 1) * 7)
    if start_day > last_day:
        raise ValueError("week_of_month tidak valid untuk bulan yang dipilih")

    end_day = last_day if week_of_month == 4 else min(start_day + 6, last_day)
    return date(parsed_year, parsed_month, start_day), date(parsed_year, parsed_month, end_day), period_input
