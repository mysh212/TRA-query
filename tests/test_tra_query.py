"""Unit tests for tra_query offline station resolution, headers, and API payloads."""

from __future__ import annotations

import hashlib
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from typing import Any
from unittest.mock import patch

from tra_query.cli import main
from tra_query.client import (
    CODE_SALT,
    TAIPEI_TZ,
    TraClient,
    build_headers,
    compute_code,
    evaluate_sale_date,
    extract_sale_window,
    format_discount_zh,
)
from tra_query.stations import resolve_station, search_stations


class StationLookupTests(unittest.TestCase):
    def test_resolve_by_code_and_name_variants(self) -> None:
        self.assertEqual(resolve_station("1000").name_zh, "臺北")
        self.assertEqual(resolve_station("台北").code, "1000")
        self.assertEqual(resolve_station("台北站").code, "1000")
        self.assertEqual(resolve_station("Taipei").code, "1000")
        self.assertEqual(resolve_station("高雄").code, "4400")

    def test_search_stations(self) -> None:
        results = search_stations("花蓮")
        codes = {s.code for s in results}
        self.assertIn("7000", codes)

    def test_resolve_unknown_raises(self) -> None:
        with self.assertRaises(ValueError):
            resolve_station("不存在車站")


class ClientProtocolTests(unittest.TestCase):
    def test_build_headers_and_code_hash(self) -> None:
        ts = "20261203020000"
        expected_sha256 = hashlib.sha256(f"{CODE_SALT}{ts}".encode()).hexdigest().lower()
        expected_md5 = hashlib.md5(f"{CODE_SALT}{ts}".encode()).hexdigest().lower()

        self.assertEqual(compute_code(ts, "sha256"), expected_sha256)
        self.assertEqual(compute_code(ts, "md5"), expected_md5)

        headers = build_headers(
            time_str=ts,
            device_id="dev-123",
            token="jwt-abc",
            hash_algo="sha256",
        )
        self.assertEqual(headers["time"], ts)
        self.assertEqual(headers["code"], expected_sha256)
        self.assertEqual(headers["deviceId"], "dev-123")
        self.assertEqual(headers["token"], "jwt-abc")
        self.assertEqual(headers["version"], "2.2.6-756")
        self.assertEqual(headers["lang"], "zh-TW")

    def test_query_timetable_payload_and_endpoint(self) -> None:
        captured: dict[str, Any] = {}

        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            captured["url"] = url
            captured["headers"] = headers
            captured["body"] = json.loads(body.decode("utf-8"))
            return {"status": 0, "message": "OK", "data": []}

        client = TraClient(device_id="dev-1", transport=fake_transport)
        res = client.query_timetable(
            start_station="1000",
            end_station="4400",
            date="2026-12-10",
            start_time="08:00",
            end_time="18:00",
        )
        self.assertEqual(res["status"], 0)
        self.assertEqual(
            captured["url"],
            "https://www.trc.com.tw/tra-tip-web/ptr/pts133/queryByNomalNew",
        )
        self.assertEqual(captured["body"]["tripStartStaCode"], "1000")
        self.assertEqual(captured["body"]["tripEndStaCode"], "4400")
        self.assertEqual(captured["body"]["tripStartTimeBegin"], "2026-12-10 08:00:00")
        self.assertEqual(captured["body"]["qryStrategy"], "DIRECT_ONLY")

    def test_query_seats_switches_between_time_and_trnno(self) -> None:
        urls: list[str] = []
        bodies: list[Any] = []

        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            urls.append(url)
            bodies.append(json.loads(body.decode("utf-8")))
            return {"status": 0, "message": "OK", "data": []}

        client = TraClient(device_id="dev-1", transport=fake_transport)
        client.query_seats(
            start_station="1000",
            end_station="7000",
            date="2026-12-10",
            ticket_count=2,
        )
        client.query_seats(
            start_station="1000",
            end_station="7000",
            date="2026-12-10",
            train_nos=["408", "410"],
            ticket_count=2,
        )

        self.assertEqual(
            urls[0],
            "https://www.trc.com.tw/tra-tip-web/ptr/pts131/qryseat/time",
        )
        self.assertEqual(bodies[0][0]["queryType"], "trnClass")
        self.assertEqual(bodies[0][0]["tktNorOrderCnt"], 2)

        self.assertEqual(
            urls[1],
            "https://www.trc.com.tw/tra-tip-web/ptr/pts131/qryseat/trnno",
        )
        self.assertEqual(bodies[1][0]["queryType"], "trainNo")
        self.assertEqual(bodies[1][0]["trainNos"], ["408", "410"])
        self.assertEqual(bodies[1][0]["staStartDate"], "2026-12-10 00:00:00")

    def test_query_by_train_no_payload(self) -> None:
        captured: dict[str, Any] = {}

        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            captured["url"] = url
            captured["body"] = json.loads(body.decode("utf-8"))
            return {"status": 0, "message": "OK", "data": []}

        client = TraClient(device_id="dev-1", transport=fake_transport)
        client.query_by_train_no(date="2026-12-10", train_nos=["123"])
        self.assertEqual(
            captured["url"],
            "https://www.trc.com.tw/tra-tip-web/ptr/pts134/queryByTrainNo",
        )
        self.assertEqual(captured["body"]["trnDate"], "2026-12-10 00:00:00")
        self.assertEqual(captured["body"]["trainNoList"], ["123"])

    def test_invalid_hash_algo_raises(self) -> None:
        with self.assertRaises(ValueError):
            compute_code("20261203020000", "crc32")

    def test_sale_window_and_date_evaluation(self) -> None:
        commons_resp = {
            "status": 0,
            "data": {
                "bookTktMinDays": [0],
                "bookTktMaxDays": [28],
                "nonReservedSeatDates": ["2026-12-25"],
            },
        }
        def_param_resp = {
            "status": 0,
            "data": {
                "MAX_TIME_SCHEDULE_DATE_LIMIT": 45,
                "FIT_PRESALE_RANGE": {"startDay": 1, "endDay": 28},
                "APP_LAST_BOOKING_TIME": 15,
            },
        }
        now = datetime(2026, 12, 3, 10, 0, tzinfo=TAIPEI_TZ)
        window = extract_sale_window(commons_resp, def_param_resp, now=now)
        self.assertEqual(window.today, "2026-12-03")
        self.assertEqual(window.min_date, "2026-12-03")
        self.assertEqual(window.max_date, "2026-12-31")
        self.assertEqual(window.schedule_max_date, "2027-01-17")
        self.assertEqual(window.non_reserved_dates, ["2026-12-25"])

        ok_res = evaluate_sale_date("2026-12-31", window)
        self.assertTrue(ok_res.can_purchase)

        too_early = evaluate_sale_date("2026-12-02", window)
        self.assertFalse(too_early.can_purchase)

        too_late = evaluate_sale_date("2027-01-10", window)
        self.assertFalse(too_late.can_purchase)
        self.assertEqual(too_late.open_sale_date, "2026-12-13")

    def test_query_discount_info_payload_and_format(self) -> None:
        captured: dict[str, Any] = {}

        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            captured["url"] = url
            captured["body"] = json.loads(body.decode("utf-8"))
            return {
                "status": 0,
                "data": {
                    "earlyBirdTkt": True,
                    "earlyBirdTktDis": 0.8,
                    "collegeStudentTKt": True,
                    "collegeStudentTktDis": 0.75,
                },
            }

        client = TraClient(device_id="dev-1", transport=fake_transport)
        res = client.query_discount_info(
            train_no="123",
            date="2026-12-10",
            start_station="1000",
            end_station="4400",
        )
        self.assertEqual(
            captured["url"],
            "https://www.trc.com.tw/tra-tip-web/ptr/queryDiscountInfo",
        )
        self.assertEqual(captured["body"]["trnNo"], "123")
        self.assertEqual(captured["body"]["trnDate"], "2026-12-10 00:00:00")
        self.assertEqual(captured["body"]["mile"], 400)
        self.assertEqual(captured["body"]["seatKindCode"], 0)
        self.assertEqual(format_discount_zh(res["data"]["collegeStudentTktDis"]), "75折")
        self.assertEqual(format_discount_zh(0.7), "7折")
        self.assertEqual(format_discount_zh(0.85), "85折")
        self.assertEqual(format_discount_zh(0.5), "5折")
        self.assertEqual(format_discount_zh(1.0), "原價")
        self.assertEqual(format_discount_zh(7.5), "75折")
        self.assertEqual(format_discount_zh(None), "")


class CliTests(unittest.TestCase):
    def test_cli_stations_and_dry_run_seats(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["stations", "台北", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data[0]["code"], "1000")

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = main(
                [
                    "--hash-algo",
                    "md5",
                    "seats",
                    "--from",
                    "台北",
                    "--to",
                    "高雄",
                    "--date",
                    "2026-12-10",
                    "--dry-run",
                ]
            )
        self.assertEqual(rc2, 0)
        dry = json.loads(buf2.getvalue())
        self.assertTrue(dry["dry_run"])
        self.assertEqual(
            dry["url"],
            "https://www.trc.com.tw/tra-tip-web/ptr/pts131/qryseat/time",
        )
        self.assertEqual(dry["body"][0]["startStaCode"], "1000")
        self.assertEqual(dry["body"][0]["endStaCode"], "4400")

    def test_cli_precheck_blocks_unpurchasable_date_and_skip_flag_allows(self) -> None:
        calls: list[str] = []

        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            calls.append(url)
            if url.endswith("/commons"):
                return {
                    "status": 0,
                    "data": {
                        "bookTktMinDays": [0],
                        "bookTktMaxDays": [28],
                        "nonReservedSeatDates": [],
                    },
                }
            return {
                "status": 0,
                "data": [
                    {
                        "trainNo": "123",
                        "startTime": "2026-12-10 08:00:00",
                        "arriveTime": "2026-12-10 12:00:00",
                        "adultTktPrice": 800,
                        "isHaveSeat": True,
                        "hasStand": False,
                        "earlyBirdTkt": True,
                        "earlyBirdTktDis": 0.8,
                        "collegeStudentTKt": True,
                        "collegeStudentTktDis": 0.75,
                    }
                ],
            }

        fixed_now = datetime(2026, 12, 3, 10, 0, tzinfo=TAIPEI_TZ)
        with (
            patch("tra_query.client.datetime") as mock_dt,
            patch("tra_query.client._default_transport", side_effect=fake_transport),
        ):
            mock_dt.now.return_value = fixed_now
            mock_dt.strptime.side_effect = datetime.strptime

            # Out-of-window date must stop BEFORE calling qryseat/time
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = main(["seats", "--from", "台北", "--to", "高雄", "--date", "2099-01-15"])
            self.assertEqual(rc, 1)
            self.assertIn("尚未開放購買", err_buf.getvalue())
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0].endswith("/commons"))

            # Within-window date calls /commons then /pts131/qryseat/time and shows exact discount
            calls.clear()
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc_ok = main(["seats", "--from", "台北", "--to", "高雄", "--date", "2026-12-10"])
            self.assertEqual(rc_ok, 0)
            self.assertEqual(len(calls), 2)
            self.assertTrue(calls[0].endswith("/commons"))
            self.assertTrue(calls[1].endswith("/pts131/qryseat/time"))
            rendered = out_buf.getvalue()
            self.assertIn("早鳥8折(約640元)", rendered)
            self.assertIn("大學生75折(約600元)", rendered)

            # --skip-date-check skips /commons
            calls.clear()
            out_buf2 = io.StringIO()
            with redirect_stdout(out_buf2):
                rc_skip = main(
                    ["seats", "--from", "台北", "--to", "高雄", "--date", "2099-01-15", "--skip-date-check"]
                )
            self.assertEqual(rc_skip, 0)
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0].endswith("/pts131/qryseat/time"))

    def test_cli_timetable_train_sale_dates_and_discount_rendering(self) -> None:
        def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, Any]:
            if url.endswith("/commons"):
                return {
                    "status": 0,
                    "data": {
                        "bookTktMinDays": [0],
                        "bookTktMaxDays": [28],
                        "nonReservedSeatDates": ["2026-12-25"],
                    },
                }
            if url.endswith("/defParam"):
                return {
                    "status": 0,
                    "data": {
                        "MAX_TIME_SCHEDULE_DATE_LIMIT": 45,
                        "APP_LAST_BOOKING_TIME": 15,
                    },
                }
            if url.endswith("/pts133/queryByNomalNew"):
                return {
                    "status": 0,
                    "data": [
                        {
                            "tripStartDepTime": "2026-12-10 08:00:00",
                            "tripEndArrTime": "2026-12-10 12:00:00",
                            "runningTime": "04:00",
                            "tktPrice": 400,
                            "childPrice": 200,
                            "ptrTrainResults": [
                                {
                                    "trainNo": "123",
                                    "discountInfoMap": {
                                        "COLLEGE_STUDENT": {"discountRate": 0.7},
                                    },
                                }
                            ],
                        }
                    ],
                }
            if url.endswith("/queryDiscountInfo"):
                return {
                    "status": 0,
                    "data": {
                        "collegeStudentTKt": True,
                        "collegeStudentTktDis": 0.85,
                        "earlyBirdTkt": False,
                        "earlyBirdTktDis": None,
                    },
                }
            return {"status": 0, "data": []}

        fixed_now = datetime(2026, 12, 3, 10, 0, tzinfo=TAIPEI_TZ)
        with (
            patch("tra_query.client.datetime") as mock_dt,
            patch("tra_query.client._default_transport", side_effect=fake_transport),
        ):
            mock_dt.now.return_value = fixed_now
            mock_dt.strptime.side_effect = datetime.strptime

            sale_buf = io.StringIO()
            with redirect_stdout(sale_buf):
                rc_sale = main(["sale-dates", "--date", "2026-12-10"])
            self.assertEqual(rc_sale, 0)
            self.assertIn("2026-12-03 ～ 2026-12-31", sale_buf.getvalue())
            self.assertIn("可購買", sale_buf.getvalue())

            tt_buf = io.StringIO()
            with redirect_stdout(tt_buf):
                rc_tt = main(["timetable", "--from", "台北", "--to", "高雄", "--date", "2026-12-10"])
            self.assertEqual(rc_tt, 0)
            self.assertIn("大學生7折(約280元)", tt_buf.getvalue())

            disc_buf = io.StringIO()
            with redirect_stdout(disc_buf):
                rc_disc = main(
                    ["discount", "--from", "台北", "--to", "高雄", "--date", "2026-12-10", "--train-no", "123"]
                )
            self.assertEqual(rc_disc, 0)
            self.assertIn("大學生優惠: 是 — 85折", disc_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
