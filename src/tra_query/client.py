"""HTTP client replicating TRA e-Booking (tw.gov.tra.twtraffic v2.2.6) query APIs."""

from __future__ import annotations

import hashlib
import json
import ssl
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

BASE_URL = "https://www.trc.com.tw/tra-tip-web/ptr"
APP_VERSION = "2.2.6-756"
CODE_SALT = "eeit8910venom"
TAIPEI_TZ = ZoneInfo("Asia/Taipei")
SUPPORTED_HASH_ALGOS = ("sha256", "md5", "sha1", "sha512")

TransportFn = Callable[[str, dict[str, str], bytes, float], dict[str, Any]]


class TraApiError(RuntimeError):
    """Raised when the TRA API returns a network, HTTP, or business error."""

    def __init__(self, message: str, status: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = payload


def compute_code(time_str: str, hash_algo: str = "sha256") -> str:
    """Compute the 'code' header from CODE_SALT + yyyyMMddHHmmss."""
    algo = hash_algo.lower()
    if algo not in SUPPORTED_HASH_ALGOS:
        raise ValueError(
            f"不支援的雜湊演算法 '{hash_algo}'，請使用: {', '.join(SUPPORTED_HASH_ALGOS)}"
        )
    digest = hashlib.new(algo, f"{CODE_SALT}{time_str}".encode("utf-8")).hexdigest()
    return digest.lower()


def build_headers(
    *,
    time_str: str | None = None,
    device_id: str | None = None,
    lang: str = "zh-TW",
    token: str = "",
    recaptcha_token: str = "",
    model: str = "Google_Pixel 8",
    hash_algo: str = "sha256",
) -> dict[str, str]:
    """Build HTTP headers matching WebApi.getHeader in tw.gov.tra.twtraffic."""
    ts = time_str or datetime.now(TAIPEI_TZ).strftime("%Y%m%d%H%M%S")
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json",
        "time": ts,
        "code": compute_code(ts, hash_algo=hash_algo),
        "deviceId": device_id or str(uuid.uuid4()),
        "lang": "zh-TW" if lang.startswith("zh") else "en-US",
        "recaptchaToken": recaptcha_token,
        "version": APP_VERSION,
        "model": model,
    }
    if token:
        headers["token"] = token
    return headers


def _default_transport(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout: float,
) -> dict[str, Any]:
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise TraApiError(
            f"HTTP {exc.code} 錯誤 ({url}): {err_body[:300]}",
            status=exc.code,
            payload=err_body,
        ) from exc
    except urllib.error.URLError as exc:
        raise TraApiError(f"網路連線失敗 ({url}): {exc.reason}") from exc

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TraApiError(f"回應非合法 JSON ({url}): {raw[:200]}", payload=raw) from exc

    if isinstance(parsed, dict) and parsed.get("status") not in (None, 0):
        raise TraApiError(
            f"API 錯誤 status={parsed.get('status')}: {parsed.get('message')}",
            status=parsed.get("status"),
            payload=parsed,
        )
    return parsed


@dataclass(frozen=True)
class SaleWindow:
    """Ticket presale window parsed from TRA /commons and /defParam responses."""

    today: str
    min_days: int
    max_days: int
    min_date: str
    max_date: str
    non_reserved_dates: list[str]
    schedule_max_days: int | None = None
    schedule_max_date: str | None = None
    fit_presale_range: dict[str, Any] | None = None
    non_rsv_fit_presale_range: dict[str, Any] | None = None
    last_booking_time: int | None = None
    app_last_booking_time: int | None = None


@dataclass(frozen=True)
class SaleDateCheckResult:
    """Result of checking whether a riding date is currently open for purchase."""

    target_date: str
    can_purchase: bool
    reason: str
    open_sale_date: str | None
    window: SaleWindow


def parse_date_str(date_str: str) -> date:
    """Parse strict YYYY-MM-DD date string or raise ValueError."""
    raw = date_str.strip().split(" ", 1)[0]
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"日期格式錯誤 '{date_str}'，請使用 YYYY-MM-DD") from exc


def discount_ratio(rate: float | int | None) -> float | None:
    """Normalize a TRA discount number (e.g., 0.75, 7.5, or 75) into ratio in (0, 1]."""
    if rate is None:
        return None
    val = float(rate)
    if val <= 0:
        return None
    if val <= 1.0:
        return val
    if val <= 10.0:
        return val / 10.0
    if val <= 100.0:
        return val / 100.0
    return None


def format_discount_zh(rate: float | int | None) -> str:
    """Format a discount value into Traditional Chinese 'X折' / 'XX折' text."""
    ratio = discount_ratio(rate)
    if ratio is None:
        return ""
    if abs(ratio - 1.0) < 1e-6:
        return "原價"
    pct = round(ratio * 100.0, 4)
    if abs(pct - round(pct)) < 1e-6:
        pct_int = int(round(pct))
        if pct_int % 10 == 0:
            return f"{pct_int // 10}折"
        return f"{pct_int}折"
    return f"{ratio * 10:.2f}".rstrip("0").rstrip(".") + "折"


def _first_int(values: Any, default: int) -> int:
    if isinstance(values, list) and values:
        try:
            return int(values[0])
        except (TypeError, ValueError):
            return default
    return default


def extract_sale_window(
    commons_resp: dict[str, Any],
    def_param_resp: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
) -> SaleWindow:
    """Compute purchasable date range from /commons and optional /defParam payloads."""
    current = now.astimezone(TAIPEI_TZ) if now else datetime.now(TAIPEI_TZ)
    today_d = current.date()

    cdata = commons_resp.get("data") or {}
    if not isinstance(cdata, dict):
        cdata = {}

    min_days = _first_int(cdata.get("bookTktMinDays"), 0)
    max_days = _first_int(cdata.get("bookTktMaxDays"), 28)
    min_d = today_d + timedelta(days=min_days)
    max_d = today_d + timedelta(days=max_days)

    raw_non_rsv = cdata.get("nonReservedSeatDates") or []
    non_reserved_dates = [str(x) for x in raw_non_rsv] if isinstance(raw_non_rsv, list) else []

    ddata = (def_param_resp or {}).get("data") or {}
    if not isinstance(ddata, dict):
        ddata = {}

    sched_days = ddata.get("MAX_TIME_SCHEDULE_DATE_LIMIT")
    schedule_max_days = int(sched_days) if sched_days is not None else None
    schedule_max_date = (
        (today_d + timedelta(days=schedule_max_days)).strftime("%Y-%m-%d")
        if schedule_max_days is not None
        else None
    )

    last_booking_raw = ddata.get("LAST_BOOKING_TIME")
    app_last_booking_raw = ddata.get("APP_LAST_BOOKING_TIME")

    return SaleWindow(
        today=today_d.strftime("%Y-%m-%d"),
        min_days=min_days,
        max_days=max_days,
        min_date=min_d.strftime("%Y-%m-%d"),
        max_date=max_d.strftime("%Y-%m-%d"),
        non_reserved_dates=non_reserved_dates,
        schedule_max_days=schedule_max_days,
        schedule_max_date=schedule_max_date,
        fit_presale_range=ddata.get("FIT_PRESALE_RANGE")
        if isinstance(ddata.get("FIT_PRESALE_RANGE"), dict)
        else None,
        non_rsv_fit_presale_range=ddata.get("NON_RSV_FIT_PRESALE_RANGE")
        if isinstance(ddata.get("NON_RSV_FIT_PRESALE_RANGE"), dict)
        else None,
        last_booking_time=int(last_booking_raw) if last_booking_raw is not None else None,
        app_last_booking_time=int(app_last_booking_raw) if app_last_booking_raw is not None else None,
    )


def evaluate_sale_date(target_date: str, window: SaleWindow) -> SaleDateCheckResult:
    """Check whether target_date (YYYY-MM-DD) falls inside the open booking window."""
    target_d = parse_date_str(target_date)
    min_d = parse_date_str(window.min_date)
    max_d = parse_date_str(window.max_date)
    target_norm = target_d.strftime("%Y-%m-%d")

    if target_d < min_d:
        return SaleDateCheckResult(
            target_date=target_norm,
            can_purchase=False,
            reason=f"日期 {target_norm} 早於目前最早可購買日 {window.min_date}（已過期或不可購買）",
            open_sale_date=None,
            window=window,
        )
    if target_d > max_d:
        open_d = target_d - timedelta(days=window.max_days)
        open_str = open_d.strftime("%Y-%m-%d")
        return SaleDateCheckResult(
            target_date=target_norm,
            can_purchase=False,
            reason=(
                f"日期 {target_norm} 尚未開放購買（目前可購票區間：{window.min_date} ～ {window.max_date}，"
                f"預計 {open_str} 起開放）"
            ),
            open_sale_date=open_str,
            window=window,
        )
    return SaleDateCheckResult(
        target_date=target_norm,
        can_purchase=True,
        reason=f"日期 {target_norm} 已開放購買（可購票區間：{window.min_date} ～ {window.max_date}）",
        open_sale_date=None,
        window=window,
    )


@dataclass
class TraClient:
    """Client for querying TRA schedules, train status, and seat availability."""

    base_url: str = BASE_URL
    device_id: str = ""
    lang: str = "zh-TW"
    token: str = ""
    recaptcha_token: str = ""
    model: str = "Google_Pixel 8"
    hash_algo: str = "sha256"
    timeout: float = 15.0
    transport: TransportFn | None = None

    def __post_init__(self) -> None:
        if not self.device_id:
            self.device_id = str(uuid.uuid4())

    def post(self, path: str, payload: Any) -> dict[str, Any]:
        """Send an HTTP POST JSON request to the given endpoint path."""
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = build_headers(
            device_id=self.device_id,
            lang=self.lang,
            token=self.token,
            recaptcha_token=self.recaptcha_token,
            model=self.model,
            hash_algo=self.hash_algo,
        )
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        fn = self.transport or _default_transport
        return fn(url, headers, body, self.timeout)

    def all_stations(self) -> dict[str, Any]:
        """POST /allStation — fetch station catalog from server."""
        return self.post("allStation", {})

    def commons(self, *, version: str = "2") -> dict[str, Any]:
        """POST /commons — fetch booking day limits, train classes, and passenger types."""
        return self.post("commons", {"version": version})

    def def_param(self) -> dict[str, Any]:
        """POST /defParam — fetch global booking rules and schedule date limits."""
        return self.post("defParam", {})

    def get_sale_window(
        self,
        *,
        include_def_param: bool = True,
        now: datetime | None = None,
    ) -> SaleWindow:
        """Query /commons (and optionally /defParam) and return normalized SaleWindow."""
        commons_resp = self.commons()
        def_param_resp = self.def_param() if include_def_param else None
        return extract_sale_window(commons_resp, def_param_resp, now=now)

    def check_sale_date(
        self,
        date_str: str,
        *,
        include_def_param: bool = False,
        now: datetime | None = None,
    ) -> SaleDateCheckResult:
        """Check whether date_str can currently be purchased according to /commons."""
        window = self.get_sale_window(include_def_param=include_def_param, now=now)
        return evaluate_sale_date(date_str, window)

    def query_discount_info(
        self,
        *,
        train_no: str,
        date: str,
        start_station: str,
        end_station: str,
        mile: int = 400,
        seat_kind_code: int = 0,
    ) -> dict[str, Any]:
        """POST /queryDiscountInfo — query early-bird and college-student discount rates."""
        trn_date = date if " " in date else f"{date} 00:00:00"
        payload = {
            "trnNo": train_no,
            "trnDate": trn_date,
            "mile": mile,
            "startStaCode": start_station,
            "endStaCode": end_station,
            "seatKindCode": seat_kind_code,
        }
        return self.post("queryDiscountInfo", payload)

    def query_timetable(
        self,
        *,
        start_station: str,
        end_station: str,
        date: str,
        start_time: str = "00:00",
        end_time: str = "23:59",
        date_type: int = 0,
        train_type: int = 0,
        strategy: str = "DIRECT_ONLY",
        real_time: bool = True,
    ) -> dict[str, Any]:
        """POST /pts133/queryByNomalNew — query train timetable and fares."""
        if strategy not in ("ALL", "DIRECT_ONLY", "TRANSFER_ONLY"):
            raise ValueError("strategy 必須為 ALL、DIRECT_ONLY 或 TRANSFER_ONLY")

        payload = {
            "tripStartStaCode": start_station,
            "tripEndStaCode": end_station,
            "trnDate": f"{date} 00:00:00",
            "trnDateValue": f"{date}T00:00:00.000Z",
            "trnDateType": date_type,
            "queryType": "0",
            "trainType": train_type,
            "qryStrategy": strategy,
            "tripStartTimeBegin": f"{date} {start_time}:00",
            "tripStartTimeEnd": f"{date} {end_time}:59",
            "tripEndTimeBegin": f"{date} {start_time}:00",
            "tripEndTimeEnd": f"{date} {end_time}:59",
            "isQryTrnRealTimeInfo": "Y" if real_time else "N",
            "transWaitTimeMinByMinute": "1",
            "transWaitTimeMaxByMinute": "50",
            "transferSta": "",
            "trnDiscountFilters": [],
        }
        return self.post("pts133/queryByNomalNew", payload)

    def query_by_train_no(self, *, date: str, train_nos: list[str]) -> dict[str, Any]:
        """POST /pts134/queryByTrainNo — query specific train numbers and stops."""
        trn_date = date if " " in date else f"{date} 00:00:00"
        payload = {
            "trnDate": trn_date,
            "trainNoList": train_nos,
        }
        return self.post("pts134/queryByTrainNo", payload)

    def query_seats(
        self,
        *,
        start_station: str,
        end_station: str,
        date: str,
        start_time: str = "00:00",
        end_time: str = "23:59",
        train_nos: list[str] | None = None,
        ticket_count: int = 1,
        bicycle_count: int = 0,
        parent_child_count: int = 0,
        wheelchair_count: int = 0,
        train_type: str = "NORMAL",
        fav_seat: str = "NONE",
        trn_class_codes: list[str] | None = None,
        non_reserved_seat: bool = False,
        chg_seat: bool = False,
        order_early_bird: bool = False,
        query_by_start_time: bool = True,
        customer_id: str = "",
        cust_id_type: str = "PERSON_ID",
        page_index: int = 0,
    ) -> dict[str, Any]:
        """POST /pts131/qryseat/time or /trnno — query bookable trains & seat availability."""
        use_train_no = bool(train_nos)
        query_type = "trainNo" if use_train_no else "trnClass"
        endpoint = "pts131/qryseat/trnno" if use_train_no else "pts131/qryseat/time"

        item: dict[str, Any] = {
            "packages": "",
            "queryType": query_type,
            "tktNorOrderCnt": ticket_count,
            "bicycleCnt": bicycle_count,
            "parentChildCnt": parent_child_count,
            "wheelChairCnt": wheelchair_count,
            "isChgSeat": chg_seat,
            "favSeat": fav_seat,
            "custIdType": cust_id_type,
            "customerId": customer_id,
            "trnClassCodes": trn_class_codes if trn_class_codes is not None else [],
            "queryByStartTime": query_by_start_time,
            "orderEarlyBirdTrn": order_early_bird,
            "trainType": train_type,
            "scheduleNo": 1,
            "startStaCode": start_station,
            "endStaCode": end_station,
            "startDateTime": f"{date} {start_time}:00",
            "endDateTime": f"{date} {end_time}:59",
            "nonReservedSeat": non_reserved_seat,
            "trnDirection": "",
            "pageIndex": page_index,
        }
        if use_train_no:
            item["staStartDate"] = f"{date} {start_time}:00"
            item["trainNos"] = train_nos

        return self.post(endpoint, [item])
