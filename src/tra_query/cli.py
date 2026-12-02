"""Command-line interface for TRA timetable and seat availability queries."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Any

from tra_query.client import (
    SUPPORTED_HASH_ALGOS,
    TAIPEI_TZ,
    SaleDateCheckResult,
    SaleWindow,
    TraApiError,
    TraClient,
    discount_ratio,
    evaluate_sale_date,
    format_discount_zh,
    parse_date_str,
)
from tra_query.stations import load_stations, resolve_station, search_stations


def _today_taipei() -> str:
    return datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d")


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _make_client(args: argparse.Namespace) -> TraClient:
    def dry_transport(
        url: str, headers: dict[str, str], body: bytes, timeout: float
    ) -> dict[str, Any]:
        return {
            "dry_run": True,
            "method": "POST",
            "url": url,
            "timeout": timeout,
            "headers": headers,
            "body": json.loads(body.decode("utf-8")),
        }

    kwargs: dict[str, Any] = {
        "device_id": args.device_id or os.environ.get("TRA_DEVICE_ID", ""),
        "lang": args.lang,
        "token": args.token or os.environ.get("TRA_TOKEN", ""),
        "recaptcha_token": args.recaptcha_token
        or os.environ.get("TRA_RECAPTCHA_TOKEN", ""),
        "hash_algo": args.hash_algo,
    }
    if getattr(args, "dry_run", False):
        kwargs["transport"] = dry_transport
    return TraClient(**kwargs)


def _format_one_discount(
    label: str,
    rate: Any,
    *,
    adult_price: Any = None,
) -> str:
    """Format a discount label with specific 'X折' rate and optional estimated fare."""
    text = format_discount_zh(rate)
    if not text:
        return label
    suffix = ""
    ratio = discount_ratio(rate)
    if ratio is not None and isinstance(adult_price, (int, float)) and adult_price > 0 and ratio < 1.0:
        est = round(float(adult_price) * ratio)
        suffix = f"(約{est}元)"
    return f"{label}{text}{suffix}"


def _format_discount_tags(
    *,
    early_flag: Any = False,
    early_rate: Any = None,
    college_flag: Any = False,
    college_rate: Any = None,
    adult_price: Any = None,
) -> str:
    tags: list[str] = []
    if early_flag or discount_ratio(early_rate) is not None:
        tags.append(_format_one_discount("早鳥", early_rate, adult_price=adult_price))
    if college_flag or discount_ratio(college_rate) is not None:
        tags.append(_format_one_discount("大學生", college_rate, adult_price=adult_price))
    return ", ".join(tags)


def _discounts_from_map(discount_map: Any, *, adult_price: Any = None) -> str:
    """Extract formatted EARLY_BIRD / COLLEGE_STUDENT tags from TrainResult.discountInfoMap."""
    if not isinstance(discount_map, dict) or not discount_map:
        return ""
    early = discount_map.get("EARLY_BIRD")
    college = discount_map.get("COLLEGE_STUDENT")
    early_rate = early.get("discountRate") if isinstance(early, dict) else None
    college_rate = college.get("discountRate") if isinstance(college, dict) else None
    return _format_discount_tags(
        early_flag=isinstance(early, dict),
        early_rate=early_rate,
        college_flag=isinstance(college, dict),
        college_rate=college_rate,
        adult_price=adult_price,
    )


def _format_timetable(resp: dict[str, Any]) -> None:
    if resp.get("dry_run"):
        _print_json(resp)
        return
    rows = resp.get("data") or []
    if not rows:
        print("查無符合條件的車次資料。")
        return

    print(f"{'車次':<10} {'出發':<8} {'抵達':<8} {'行車':<8} {'全票':<6} {'半票':<6} {'優惠':<20} {'誤點/備註'}")
    print("-" * 88)
    for trip in rows:
        trains = trip.get("ptrTrainResults") or []
        train_no = (
            " -> ".join(t.get("trainNo", "") for t in trains)
            if trains
            else str(trip.get("trainNo", ""))
        )
        dep = str(trip.get("tripStartDepTime", ""))[-8:-3] or str(
            trip.get("tripStartDepTime", "")
        )
        arr = str(trip.get("tripEndArrTime", ""))[-8:-3] or str(
            trip.get("tripEndArrTime", "")
        )
        dur = str(trip.get("runningTime", ""))
        price = trip.get("tktPrice", "-")
        cprice = trip.get("childPrice", "-")

        disc_parts: list[str] = []
        for tr in trains:
            tag = _discounts_from_map(
                tr.get("discountInfoMap"),
                adult_price=tr.get("tktPrice") if len(trains) > 1 else trip.get("tktPrice"),
            )
            if tag and tag not in disc_parts:
                disc_parts.append(tag)
        disc_str = " / ".join(disc_parts) or "-"

        delay = ""
        if trains and isinstance(trains[0].get("ptrDrivingInfo"), dict):
            mins = trains[0]["ptrDrivingInfo"].get("lateMins")
            if mins:
                delay = f"晚 {mins} 分"
        alert = trip.get("trnAlertMsg") or ""
        note = " ".join(x for x in (delay, alert) if x)
        print(
            f"{train_no:<10} {dep:<8} {arr:<8} {dur:<8} {str(price):<6} {str(cprice):<6} {disc_str:<20} {note}"
        )


def _format_seats(resp: dict[str, Any]) -> None:
    if resp.get("dry_run"):
        _print_json(resp)
        return
    rows = resp.get("data") or []
    if not rows:
        print("查無可訂位班次資料。")
        return

    print(f"{'車次':<8} {'出發':<17} {'抵達':<17} {'全票':<6} {'有座':<6} {'可站票':<6} {'優惠'}")
    print("-" * 84)
    for item in rows:
        tno = str(item.get("trainNo", ""))
        dep = str(item.get("startTime", ""))
        arr = str(item.get("arriveTime", ""))
        price = item.get("adultTktPrice", "-")
        has_seat = "有" if item.get("isHaveSeat") else "無"
        has_stand = "有" if item.get("hasStand") else "無"
        disc = _format_discount_tags(
            early_flag=item.get("earlyBirdTkt"),
            early_rate=item.get("earlyBirdTktDis"),
            college_flag=item.get("collegeStudentTKt"),
            college_rate=item.get("collegeStudentTktDis"),
            adult_price=item.get("adultTktPrice"),
        )
        print(
            f"{tno:<8} {dep:<17} {arr:<17} {str(price):<6} {has_seat:<6} {has_stand:<6} {disc}"
        )


def _format_train_no(resp: dict[str, Any]) -> None:
    if resp.get("dry_run"):
        _print_json(resp)
        return
    rows = resp.get("data") or []
    if not rows:
        print("查無該車次資料。")
        return
    sta_names = {s.code: s.name_zh for s in load_stations()}
    for trn in rows:
        info = trn.get("ptrDrivingInfo") or {}
        late = info.get("lateMins")
        late_str = f"（晚 {late} 分）" if late else ""
        start_code = str(trn.get("trainStartStaCode", ""))
        end_code = str(trn.get("trainEndStaCode", ""))
        start_name = sta_names.get(start_code, start_code)
        end_name = sta_names.get(end_code, end_code)
        disc_str = _discounts_from_map(
            trn.get("discountInfoMap"),
            adult_price=trn.get("tktPrice"),
        )
        disc_suffix = f" | 優惠: {disc_str}" if disc_str else ""
        print(
            f"車次 {trn.get('trainNo')} | {start_name}({start_code}) -> {end_name}({end_code}) "
            f"| 狀態: {trn.get('trainStatus', '-')} {late_str}{disc_suffix}"
        )
        stops = trn.get("ptrTrainStopResults") or []
        if stops:
            print(f"  {'序':<4} {'車站':<10} {'到站':<8} {'離站':<8} {'備註'}")
            for st in stops:
                sc = str(st.get("stopStaCode", ""))
                sn = sta_names.get(sc, sc)
                arr = str(st.get("arrTimeStr") or st.get("arrTime") or "-")
                dep = str(st.get("depTimeStr") or st.get("depTime") or "-")
                comment = st.get("stopStaComment") or ""
                print(f"  {str(st.get('stopOrder', '')):<4} {sn:<10} {arr:<8} {dep:<8} {comment}")


def _format_sale_window(window: SaleWindow, check: SaleDateCheckResult | None = None) -> None:
    print(f"目前日期 (台北時間): {window.today}")
    print(
        f"一般車票可購買日期: {window.min_date} ～ {window.max_date} "
        f"（距今 {window.min_days} ～ {window.max_days} 天）"
    )
    if window.schedule_max_date is not None and window.schedule_max_days is not None:
        print(
            f"時刻表查詢上限日期: {window.schedule_max_date} "
            f"（最多可查 {window.schedule_max_days} 天內）"
        )
    if window.non_reserved_dates:
        print(f"自由座開放日期: {', '.join(window.non_reserved_dates)}")
    if window.fit_presale_range:
        print(
            f"台灣觀巴/套票預售天數: {window.fit_presale_range.get('startDay')} ～ "
            f"{window.fit_presale_range.get('endDay')} 天"
        )
    if window.non_rsv_fit_presale_range:
        print(
            f"自由座套票預售天數: {window.non_rsv_fit_presale_range.get('startDay')} ～ "
            f"{window.non_rsv_fit_presale_range.get('endDay')} 天"
        )
    if window.app_last_booking_time is not None or window.last_booking_time is not None:
        cutoff = window.app_last_booking_time if window.app_last_booking_time is not None else window.last_booking_time
        print(f"當日發車前最晚訂票限制: {cutoff} 分鐘")
    if check is not None:
        status = "可購買" if check.can_purchase else "不可購買"
        print(f"指定日期檢查 [{check.target_date}]: {status} — {check.reason}")


def _format_discount_info(
    resp: dict[str, Any],
    *,
    train_no: str,
    date_str: str,
    src_label: str,
    dst_label: str,
) -> None:
    if resp.get("dry_run"):
        _print_json(resp)
        return
    data = resp.get("data") or {}
    if not data:
        print("查無折扣資料。")
        return

    print(f"折扣查詢: 車次 {train_no} | {src_label} -> {dst_label} | 日期: {date_str}")
    college_ok = bool(data.get("collegeStudentTKt"))
    college_rate = data.get("collegeStudentTktDis")
    early_ok = bool(data.get("earlyBirdTkt"))
    early_rate = data.get("earlyBirdTktDis")

    if college_ok:
        rate_str = format_discount_zh(college_rate) or "適用（未提供具體折數）"
        raw_str = f" (原始倍率: {college_rate})" if college_rate is not None else ""
        print(f"  大學生優惠: 是 — {rate_str}{raw_str}")
    else:
        print("  大學生優惠: 否（本班次/日期無大學生折扣）")

    if early_ok:
        rate_str = format_discount_zh(early_rate) or "適用（未提供具體折數）"
        raw_str = f" (原始倍率: {early_rate})" if early_rate is not None else ""
        print(f"  早鳥優惠:   是 — {rate_str}{raw_str}")
    else:
        print("  早鳥優惠:   否（本班次/日期無早鳥折扣）")


def _ensure_bookable_date(client: TraClient, args: argparse.Namespace) -> SaleDateCheckResult | None:
    """Validate YYYY-MM-DD syntax and check /commons sale window before executing query."""
    parse_date_str(args.date)
    if getattr(args, "dry_run", False) or getattr(args, "skip_date_check", False):
        return None
    check = client.check_sale_date(args.date)
    if not check.can_purchase:
        raise ValueError(f"{check.reason}（若仍想強制查詢，請加上 --skip-date-check）")
    return check


def _cmd_stations(args: argparse.Namespace) -> int:
    if args.remote:
        resp = _make_client(args).all_stations()
        _print_json(resp)
        return 0

    matches = search_stations(args.keyword)
    if args.json:
        _print_json([s.__dict__ for s in matches])
        return 0
    if not matches:
        print(f"找不到符合 '{args.keyword}' 的車站。")
        return 1
    print(f"{'代碼':<6} {'中文站名':<10} {'英文站名':<22} {'縣市':<8} {'等級'}")
    print("-" * 60)
    for st in matches:
        print(f"{st.code:<6} {st.name_zh:<10} {st.name_en:<22} {st.city_zh:<8} {st.level}")
    return 0


def _cmd_sale_dates(args: argparse.Namespace) -> int:
    if args.date:
        parse_date_str(args.date)
    client = _make_client(args)
    if args.dry_run:
        requests = [client.commons()]
        if not args.no_def_param:
            requests.append(client.def_param())
        _print_json({"dry_run": True, "requests": requests})
        return 0

    window = client.get_sale_window(include_def_param=not args.no_def_param)
    check = evaluate_sale_date(args.date, window) if args.date else None
    if args.json:
        out: dict[str, Any] = {"sale_window": window.__dict__}
        if check is not None:
            out["check"] = {
                "target_date": check.target_date,
                "can_purchase": check.can_purchase,
                "reason": check.reason,
                "open_sale_date": check.open_sale_date,
            }
        _print_json(out)
    else:
        _format_sale_window(window, check)
    return 0


def _cmd_timetable(args: argparse.Namespace) -> int:
    src = resolve_station(args.from_station)
    dst = resolve_station(args.to_station)
    client = _make_client(args)
    check = _ensure_bookable_date(client, args)
    resp = client.query_timetable(
        start_station=src.code,
        end_station=dst.code,
        date=args.date,
        start_time=args.start_time,
        end_time=args.end_time,
        date_type=args.date_type,
        train_type=args.train_type,
        strategy=args.strategy,
    )
    if args.json:
        _print_json(resp)
    else:
        if not resp.get("dry_run"):
            print(f"路線: {src.name_zh}({src.code}) -> {dst.name_zh}({dst.code}) | 日期: {args.date}")
            if check is not None:
                print(f"購票日期檢查: {check.reason}")
        _format_timetable(resp)
    return 0


def _cmd_train(args: argparse.Namespace) -> int:
    client = _make_client(args)
    check = _ensure_bookable_date(client, args)
    resp = client.query_by_train_no(date=args.date, train_nos=args.train_no)
    if args.json:
        _print_json(resp)
    else:
        if not resp.get("dry_run") and check is not None:
            print(f"購票日期檢查: {check.reason}")
        _format_train_no(resp)
    return 0


def _cmd_seats(args: argparse.Namespace) -> int:
    src = resolve_station(args.from_station)
    dst = resolve_station(args.to_station)
    client = _make_client(args)
    check = _ensure_bookable_date(client, args)
    resp = client.query_seats(
        start_station=src.code,
        end_station=dst.code,
        date=args.date,
        start_time=args.start_time,
        end_time=args.end_time,
        train_nos=args.train_no,
        ticket_count=args.count,
        bicycle_count=args.bicycle_count,
        train_type=args.train_type,
        fav_seat=args.fav_seat,
        non_reserved_seat=args.non_reserved,
        customer_id=args.customer_id,
    )
    if args.json:
        _print_json(resp)
    else:
        if not resp.get("dry_run"):
            print(f"餘票查詢: {src.name_zh}({src.code}) -> {dst.name_zh}({dst.code}) | 日期: {args.date}")
            if check is not None:
                print(f"購票日期檢查: {check.reason}")
        _format_seats(resp)
    return 0


def _cmd_discount(args: argparse.Namespace) -> int:
    src = resolve_station(args.from_station)
    dst = resolve_station(args.to_station)
    client = _make_client(args)
    check = _ensure_bookable_date(client, args)
    resp = client.query_discount_info(
        train_no=args.train_no,
        date=args.date,
        start_station=src.code,
        end_station=dst.code,
        mile=args.mile,
        seat_kind_code=args.seat_kind,
    )
    if args.json:
        _print_json(resp)
    else:
        if not resp.get("dry_run") and check is not None:
            print(f"購票日期檢查: {check.reason}")
        _format_discount_info(
            resp,
            train_no=args.train_no,
            date_str=args.date,
            src_label=f"{src.name_zh}({src.code})",
            dst_label=f"{dst.name_zh}({dst.code})",
        )
    return 0


def _add_common_flags(subparser: argparse.ArgumentParser, *, with_skip_date_check: bool = True) -> None:
    if with_skip_date_check:
        subparser.add_argument(
            "--skip-date-check",
            action="store_true",
            help="略過執行前之 /commons 可購買日期檢查",
        )
    subparser.add_argument("--dry-run", action="store_true", help="僅顯示請求內容，不實際連線")
    subparser.add_argument("--json", action="store_true", help="輸出原始 JSON")


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="tra-query",
        description="台鐵 e訂通 API 查詢工具（售票日期 / 班次時刻 / 車次動態 / 剩餘座位 / 折扣折數）",
    )
    parser.add_argument(
        "--hash-algo",
        choices=SUPPORTED_HASH_ALGOS,
        default=os.environ.get("TRA_HASH_ALGO", "sha256"),
        help="計算 code header 使用的 MessageDigest 雜湊演算法（預設 sha256）",
    )
    parser.add_argument("--token", default="", help="會員登入 JWT Token（或設 TRA_TOKEN）")
    parser.add_argument(
        "--recaptcha-token", default="", help="reCAPTCHA Token（選填，或設 TRA_RECAPTCHA_TOKEN）"
    )
    parser.add_argument("--device-id", default="", help="裝置識別碼 UUID（或設 TRA_DEVICE_ID）")
    parser.add_argument("--lang", choices=("zh-TW", "en-US"), default="zh-TW", help="語系")

    sub = parser.add_subparsers(dest="command", required=True)

    p_sta = sub.add_parser("stations", help="查詢台鐵車站代碼")
    p_sta.add_argument("keyword", nargs="?", default="", help="關鍵字（代碼、中文/英文站名或縣市）")
    p_sta.add_argument("--remote", action="store_true", help="改向伺服器 POST /allStation 取得清單")
    _add_common_flags(p_sta, with_skip_date_check=False)
    p_sta.set_defaults(func=_cmd_stations)

    p_sale = sub.add_parser("sale-dates", help="查詢目前開放購買日期範圍 (/commons 與 /defParam)")
    p_sale.add_argument("--date", default="", help="順便檢查指定乘車日期 YYYY-MM-DD 是否已開放購票")
    p_sale.add_argument("--no-def-param", action="store_true", help="只查詢 /commons，不額外查 /defParam")
    _add_common_flags(p_sale, with_skip_date_check=False)
    p_sale.set_defaults(func=_cmd_sale_dates)

    p_tt = sub.add_parser("timetable", help="查詢起訖站列車時刻與票價 (pts133/queryByNomalNew)")
    p_tt.add_argument("--from", dest="from_station", required=True, help="起站名稱或代碼")
    p_tt.add_argument("--to", dest="to_station", required=True, help="訖站名稱或代碼")
    p_tt.add_argument("--date", default=_today_taipei(), help="乘車日期 YYYY-MM-DD（預設今日）")
    p_tt.add_argument("--start-time", default="00:00", help="起始時間 HH:MM")
    p_tt.add_argument("--end-time", default="23:59", help="結束時間 HH:MM")
    p_tt.add_argument("--date-type", type=int, default=0, help="0=出發時間, 1=抵達時間")
    p_tt.add_argument("--train-type", type=int, default=0, help="車種篩選代碼（0=全部）")
    p_tt.add_argument(
        "--strategy",
        choices=("DIRECT_ONLY", "ALL", "TRANSFER_ONLY"),
        default="DIRECT_ONLY",
        help="轉乘查詢策略",
    )
    _add_common_flags(p_tt)
    p_tt.set_defaults(func=_cmd_timetable)

    p_trn = sub.add_parser("train", help="依車次代碼查詢列車資訊 (pts134/queryByTrainNo)")
    p_trn.add_argument("--date", default=_today_taipei(), help="乘車日期 YYYY-MM-DD")
    p_trn.add_argument("--train-no", nargs="+", required=True, help="車次號碼，可指定多個")
    _add_common_flags(p_trn)
    p_trn.set_defaults(func=_cmd_train)

    p_seat = sub.add_parser(
        "seats", help="查詢可訂車次與剩餘座位 (pts131/qryseat/time 或 trnno)"
    )
    p_seat.add_argument("--from", dest="from_station", required=True, help="起站名稱或代碼")
    p_seat.add_argument("--to", dest="to_station", required=True, help="訖站名稱或代碼")
    p_seat.add_argument("--date", default=_today_taipei(), help="乘車日期 YYYY-MM-DD")
    p_seat.add_argument("--start-time", default="00:00", help="起始時間 HH:MM")
    p_seat.add_argument("--end-time", default="23:59", help="結束時間 HH:MM")
    p_seat.add_argument("--train-no", nargs="*", default=None, help="指定車次（選填，若指定則走 qryseat/trnno）")
    p_seat.add_argument("--count", type=int, default=1, help="一般乘車票數（預設 1）")
    p_seat.add_argument("--bicycle-count", type=int, default=0, help="兩鐵自行車數")
    p_seat.add_argument(
        "--train-type",
        choices=("NORMAL", "BUSINESS_CAR", "BICYCLE_TRAIN"),
        default="NORMAL",
        help="車廂/列車類型",
    )
    p_seat.add_argument(
        "--fav-seat",
        choices=("NONE", "TABLE", "AISLE", "WINDOW"),
        default="NONE",
        help="座位偏好",
    )
    p_seat.add_argument("--non-reserved", action="store_true", help="是否包含自由座")
    p_seat.add_argument("--customer-id", default="", help="訂票人身分證/護照號（選填）")
    _add_common_flags(p_seat)
    p_seat.set_defaults(func=_cmd_seats)

    p_disc = sub.add_parser("discount", help="查詢指定車次早鳥 / 大學生優惠折數 (/queryDiscountInfo)")
    p_disc.add_argument("--from", dest="from_station", required=True, help="起站名稱或代碼")
    p_disc.add_argument("--to", dest="to_station", required=True, help="訖站名稱或代碼")
    p_disc.add_argument("--date", default=_today_taipei(), help="乘車日期 YYYY-MM-DD")
    p_disc.add_argument("--train-no", required=True, help="車次號碼")
    p_disc.add_argument("--mile", type=int, default=400, help="里程參數（App 預設 400）")
    p_disc.add_argument("--seat-kind", type=int, default=0, help="席位別代碼（App 預設 0）")
    _add_common_flags(p_disc)
    p_disc.set_defaults(func=_cmd_discount)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, TraApiError) as exc:
        print(f"錯誤: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
