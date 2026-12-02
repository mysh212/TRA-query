# tra-query

依據 `base(1).apk`（《台鐵 e訂通》v2.2.6）逆向結果復刻的 Python + `uv` 班次時刻與剩餘座位查詢工具（純 Python 標準函式庫實作，無須額外第三方依賴）。

## 安裝與執行

```bash
cd tra_query
uv run tra-query --help
```

## 使用範例

### 1. 查詢台鐵車站代碼（使用從 APK 內建資料匯出的 240 個車站）

```bash
uv run tra-query stations 台北
uv run tra-query stations Taichung
```

### 2. 查詢售票日期範圍 (`POST /commons` 與 `/defParam`)

`timetable`、`train`、`seats` 與 `discount` 在執行前預設都會先向 `/commons` 檢查目標日期是否在開放購買期間內，若未開放則阻擋執行（可加 `--skip-date-check` 略過）：

```bash
uv run tra-query sale-dates
uv run tra-query sale-dates --date 2026-12-25
```

### 3. 查詢班次時刻、票價與優惠折數 (`POST /pts133/queryByNomalNew`)

```bash
uv run tra-query timetable --from 台北 --to 高雄 --date 2026-12-10 --start-time 08:00 --end-time 18:00
```

### 4. 依車次查詢停靠與誤點動態 (`POST /pts134/queryByTrainNo`)

```bash
uv run tra-query train --date 2026-12-10 --train-no 123 125
```

### 5. 查詢可訂位班次、剩餘座位與大學生優惠折數 (`POST /pts131/qryseat/time` 或 `trnno`)

```bash
# 依時段查詢有座班次（會顯示早鳥 / 大學生具體折數與估算票價）
uv run tra-query seats --from 台北 --to 花蓮 --date 2026-12-10 --start-time 07:00 --end-time 12:00 --count 2

# 指定車次查詢
uv run tra-query seats --from 台北 --to 花蓮 --date 2026-12-10 --train-no 408 410
```

### 6. 單獨查詢指定車次的早鳥 / 大學生優惠折數 (`POST /queryDiscountInfo`)

```bash
uv run tra-query discount --from 台北 --to 高雄 --date 2026-12-10 --train-no 123
```

### 7. 僅檢查送出的 HTTP Headers 與 JSON Payload（`--dry-run`）

```bash
uv run tra-query seats --from 台北 --to 高雄 --date 2026-12-10 --dry-run
```

## 逆向限制與注意事項

1. **Header `code` 雜湊演算法**：在 APK 的 `WebApi.getHeader` 中，`code` 是將 `"eeit8910venom" + yyyyMMddHHmmss` 送入 `Lzzrv`（內部呼叫 `MessageDigest.getInstance(alg)`）產生小寫 Hex 字串，但演算法字串 `alg` 經混淆器反射表加密未能靜態明文還原。本工具預設使用 `sha256`，並提供 `--hash-algo {sha256,md5,sha1,sha512}`（或環境變數 `TRA_HASH_ALGO`）供實測時切換。
2. **伺服器憑證與 Token / reCAPTCHA 驗證**：
   - 依實機環境不同，部分 `pts131/*` 端點或高頻請求可能會要求有效會員 JWT（`--token` / `TRA_TOKEN`）或由 Google reCAPTCHA SDK 簽發的 `recaptchaToken`（`--recaptcha-token` / `TRA_RECAPTCHA_TOKEN`）。
   - 本工具不內建任何自動破解或繞過 reCAPTCHA 之機制。

## 執行單元測試

```bash
uv run python -m unittest discover -s tests -v
```
