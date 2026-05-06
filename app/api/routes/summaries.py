"""
=== ROUTES : SUMMARIES ===
Ringkasan tiket harian untuk widget "Analisis Tiket per Hari".

Best-practice desain:
- Single endpoint agar frontend tidak perlu pindah-pindah route
- Satu source table canonical (analytics.ticket_daily_helpdesk_summary)
- Scope data jelas: all (semua helpdesk) atau helpdesk (spesifik)

Mode period:
- weekly: 7 hari dalam week_of_month tertentu
- monthly: agregasi per minggu ke-1..4 dalam bulan terpilih
"""

from datetime import date, datetime, timedelta
import calendar
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
import psycopg2
from app.api.auth.models import TokenPayload
from app.api.auth.dependencies import get_current_user
from app.api.auth.signature import verify_hmac_signature
from psycopg2.extras import RealDictCursor
import os
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from app.api.utils.periods import PeriodRequest, resolve_period_range

load_dotenv()

router = APIRouter(
	prefix="/api/summaries",
	tags=["Summaries"],
	dependencies=[Depends(verify_hmac_signature)],
)


def get_db_connection():
	try:
		return psycopg2.connect(
			host=os.getenv("DB_HOST", "localhost"),
			port=os.getenv("DB_PORT", "5433"),
			database=os.getenv("DB_NAME", "helpdesk_analytics"),
			user=os.getenv("DB_USER", "helpdesk"),
			password=os.getenv("DB_PASSWORD", "helpdesk123"),
			cursor_factory=RealDictCursor,
		)
	except psycopg2.Error as error:
		raise HTTPException(status_code=500, detail=f"Gagal terhubung ke database: {str(error)}")


def format_response(status: str, message: str, data=None):
	return {"status": status, "message": message, "data": data}


def normalize_optional_text(value: Optional[str]) -> Optional[str]:
	if value is None:
		return None
	cleaned = value.strip()
	return cleaned if cleaned else None


class SummaryTrendRequest(PeriodRequest):
	sort_by: Optional[str] = Field(
		default=None,
		description=(
			"Mode ringkasan: all (semua helpdesk) atau helpdesk (spesifik helpdesk). "
			"Jika helpdesk, wajib isi helpdesk_id atau helpdesk_name"
		),
		example="all",
	)
	helpdesk_name: Optional[str] = Field(
		default=None,
		description=(
			"Filter nama helpdesk (contains, TIDAK case-sensitive). "
			"Contoh: 'reski', 'Reski', 'RESKI' menghasilkan filter yang sama"
		),
		example="reski",
	)
	helpdesk_id: Optional[str] = Field(
		default=None,
		description="Filter user_id helpdesk (exact match, mengabaikan dash dan huruf besar/kecil)",
		example="5",
	)

	class Config:
		schema_extra = {
			"examples": [
				{"period": "weekly", "year": 2026, "month": 4, "week_of_month": 4, "sort_by": "all"},
				{
					"period": "weekly",
					"year": 2026,
					"month": 4,
					"week_of_month": 4,
					"sort_by": "helpdesk",
					"helpdesk_name": "reski",
				},
				{"period": "monthly", "year": 2026, "month": 4, "sort_by": "all"},
			]
		}


class SummaryPoint(BaseModel):
	key: str = Field(description="Key data point untuk frontend", example="2026-04-23")
	label: str = Field(description="Label yang dipakai di chart", example="23 Apr")
	ticket_count: int = Field(description="Jumlah tiket pada label tersebut", example=528)


class SummarySelectedHelpdesk(BaseModel):
	id: Optional[str] = Field(default=None, description="ID helpdesk hasil filter", example="5")
	name: Optional[str] = Field(default=None, description="Nama helpdesk hasil filter", example="Reski Windradiaksa")


class SummaryData(BaseModel):
	period: str = Field(description="Periode yang dipilih", example="weekly")
	period_label: str = Field(description="Label periode untuk UI", example="Apr 2026, Minggu 4")
	group_by: str = Field(description="Sumbu X chart: day atau week", example="day")
	start_date: str = Field(description="Tanggal awal range", example="2026-04-22")
	end_date: str = Field(description="Tanggal akhir range", example="2026-04-28")
	scope: str = Field(description="Scope data: all atau helpdesk", example="all")
	selected_helpdesk: Optional[SummarySelectedHelpdesk] = None
	points: list[SummaryPoint] = Field(description="Daftar titik chart")


class SummaryTrendResponse(BaseModel):
	status: str = Field(description="Status response API", example="success")
	message: str = Field(description="Pesan hasil proses", example="Berhasil mengambil summary trend Apr 2026, Minggu 4")
	data: SummaryData


class ApiErrorResponse(BaseModel):
	detail: str = Field(description="Detail error", example="Nilai period hanya boleh 'weekly' atau 'monthly'")


def _resolve_scope(payload: SummaryTrendRequest) -> tuple[str, Optional[str], Optional[str], str]:
	scope = (normalize_optional_text(payload.sort_by) or "all").lower()
	if scope not in ["all", "helpdesk"]:
		raise HTTPException(status_code=400, detail="Nilai sort_by hanya boleh 'all' atau 'helpdesk'")

	helpdesk_id = normalize_optional_text(payload.helpdesk_id)
	helpdesk_name = normalize_optional_text(payload.helpdesk_name)

	if scope == "helpdesk" and not helpdesk_id and not helpdesk_name:
		raise HTTPException(
			status_code=400,
			detail="Untuk sort_by='helpdesk', isi minimal salah satu: helpdesk_id atau helpdesk_name",
		)

	normalized_id = None
	if helpdesk_id:
		normalized_id = helpdesk_id.lower().replace("-", "")

	return scope, normalized_id, helpdesk_name, "day" if (normalize_optional_text(payload.period) or "weekly") == "weekly" else "week"


def _month_label(month_value: int) -> str:
	return calendar.month_abbr[month_value]


def _period_label(period: str, start_date_value: date) -> str:
	month_text = _month_label(start_date_value.month)
	if period == "monthly":
		return f"{month_text} {start_date_value.year}"
	week_index = ((start_date_value.day - 1) // 7) + 1
	return f"{month_text} {start_date_value.year}, Minggu {week_index}"


def _build_where_clause(
	start_date_value: date,
	end_date_value: date,
	scope: str,
	helpdesk_id: Optional[str],
	helpdesk_name: Optional[str],
) -> tuple[str, list]:
	where_parts = ["ticket_date >= %s", "ticket_date <= %s"]
	params: list = [start_date_value, end_date_value]

	if scope == "helpdesk":
		if helpdesk_id:
			where_parts.append("REPLACE(LOWER(user_id), '-', '') = %s")
			params.append(helpdesk_id)
		if helpdesk_name:
			where_parts.append("LOWER(COALESCE(name, '')) LIKE %s")
			params.append(f"%{helpdesk_name.lower()}%")

	return " AND ".join(where_parts), params


def _fetch_selected_helpdesk(
	scope: str,
	where_sql: str,
	params: list,
) -> Optional[dict]:
	if scope == "all":
		return None

	connection = get_db_connection()
	cursor = connection.cursor()
	try:
		cursor.execute(
			f"""
			SELECT user_id, name
			FROM analytics.ticket_daily_helpdesk_summary
			WHERE {where_sql}
			GROUP BY user_id, name
			ORDER BY SUM(daily_ticket) DESC, name ASC
			LIMIT 1
			""",
			params,
		)
		row = cursor.fetchone()
		if not row:
			return None
		return {"id": row["user_id"], "name": row["name"]}
	finally:
		cursor.close()
		connection.close()


def _fetch_weekly_points(where_sql: str, params: list, start_date_value: date, end_date_value: date) -> list[dict]:
	connection = get_db_connection()
	cursor = connection.cursor()
	try:
		cursor.execute(
			f"""
			SELECT ticket_date, SUM(daily_ticket)::INTEGER AS ticket_count
			FROM analytics.ticket_daily_helpdesk_summary
			WHERE {where_sql}
			GROUP BY ticket_date
			ORDER BY ticket_date ASC
			""",
			params,
		)
		rows = cursor.fetchall()
	finally:
		cursor.close()
		connection.close()

	mapped = {row["ticket_date"]: int(row["ticket_count"]) for row in rows}

	points: list[dict] = []
	current_date = start_date_value
	while current_date <= end_date_value:
		points.append(
			{
				"key": current_date.isoformat(),
				"label": current_date.strftime("%d %b"),
				"ticket_count": mapped.get(current_date, 0),
			}
		)
		current_date += timedelta(days=1)

	return points


def _fetch_monthly_points(where_sql: str, params: list) -> list[dict]:
	connection = get_db_connection()
	cursor = connection.cursor()
	try:
		cursor.execute(
			f"""
			SELECT
				CASE
					WHEN EXTRACT(DAY FROM ticket_date)::INTEGER BETWEEN 1 AND 7 THEN 1
					WHEN EXTRACT(DAY FROM ticket_date)::INTEGER BETWEEN 8 AND 14 THEN 2
					WHEN EXTRACT(DAY FROM ticket_date)::INTEGER BETWEEN 15 AND 21 THEN 3
					ELSE 4
				END AS week_of_month,
				SUM(daily_ticket)::INTEGER AS ticket_count
			FROM analytics.ticket_daily_helpdesk_summary
			WHERE {where_sql}
			GROUP BY week_of_month
			ORDER BY week_of_month ASC
			""",
			params,
		)
		rows = cursor.fetchall()
	finally:
		cursor.close()
		connection.close()

	mapped = {int(row["week_of_month"]): int(row["ticket_count"]) for row in rows}
	return [
		{"key": f"W{week_index}", "label": f"Minggu {week_index}", "ticket_count": mapped.get(week_index, 0)}
		for week_index in [1, 2, 3, 4]
	]


@router.post(
	"/trend",
	summary="Get Summary Trend",
	response_model=SummaryTrendResponse,
	response_model_exclude_none=True,
	responses={
		400: {"model": ApiErrorResponse, "description": "Validasi request gagal"},
		500: {"model": ApiErrorResponse, "description": "Kesalahan internal server/database"},
	},
	description=(
		"Mengambil ringkasan tiket untuk widget Analisis Tiket per Hari.\n\n"
		"Mode period:\n"
		"- weekly: 7 hari dalam week_of_month\n"
		"- monthly: agregasi Minggu 1..4 dalam bulan terpilih\n\n"
		"Mode scope:\n"
		"- sort_by=all: semua helpdesk\n"
		"- sort_by=helpdesk: wajib helpdesk_id atau helpdesk_name"
	),
)
def get_summary_trend(payload: SummaryTrendRequest, current_user: TokenPayload = Depends(get_current_user)):
	try:
		try:
			start_date_value, end_date_value, period_key = resolve_period_range(payload)
		except ValueError as err:
			raise HTTPException(status_code=400, detail=str(err))
		scope, helpdesk_id, helpdesk_name, group_by = _resolve_scope(payload)
		period_label = _period_label(period_key, start_date_value)

		where_sql, params = _build_where_clause(
			start_date_value=start_date_value,
			end_date_value=end_date_value,
			scope=scope,
			helpdesk_id=helpdesk_id,
			helpdesk_name=helpdesk_name,
		)

		if period_key == "weekly":
			points = _fetch_weekly_points(where_sql, params, start_date_value, end_date_value)
		else:
			points = _fetch_monthly_points(where_sql, params)

		selected_helpdesk = _fetch_selected_helpdesk(scope, where_sql, params)

		return format_response(
			status="success",
			message=f"Berhasil mengambil summary trend {period_label}",
			data={
				"period": period_key,
				"period_label": period_label,
				"group_by": group_by,
				"start_date": start_date_value.isoformat(),
				"end_date": end_date_value.isoformat(),
				"scope": scope,
				"selected_helpdesk": selected_helpdesk,
				"points": points,
			},
		)

	except HTTPException:
		raise
	except psycopg2.Error as db_error:
		raise HTTPException(status_code=500, detail=f"Kesalahan database: {str(db_error)}")
	except Exception as general_error:
		raise HTTPException(status_code=500, detail=f"Kesalahan internal server: {str(general_error)}")