# 《台鐵 e訂通》(`tw.gov.tra.twtraffic` v2.2.6) API 清冊與完整訂票流程

> 本文件依據對 `base(1).apk`（`versionName="2.2.6"`、`versionCode="756"`）之 DEX 類別、欄位與呼叫鏈進行靜態分析整理而成，所有 API 路徑、DTO 模型與類別名稱均對應 APK 內實際觀察結果。

---

## 一、網路通訊架構與請求規格

### 1.1 通訊層實作
- **核心類別**：`tw.gov.tra.twtraffic.api.WebApi`、`tw.gov.tra.twtraffic.api.WebApiResponse`
- **底層框架**：**Volley**（`com.android.volley.Request` 之封裝類別 `Lzzse$MediaBrowserCompatItemReceiver`）搭配 **Gson**（`com.google.gson.Gson`）進行 JSON 請求與回應反序列化。
- **憑證固定（Certificate Pinning）**：`WebApi.HttpCerts` 對應 APK 內建之 X.509 憑證資源（包含 `tip-sit.railway.gov.tw` 與 `HiPKI Root CA - G1`），由 `sendSC(...)` 載入驗證。
- **共用回應處理（`WebApiResponse`）**：
  - 所有回應均繼承 `BaseResult`（`status: Integer`、`message: String`）。
  - 檢查回應標頭 `token` 以更新登入憑證（`refresh t=`）。
  - 若 `status == 401`，觸發強制登出（`logout`）；亦處理 `status == 419` 等狀態碼。

### 1.2 通用 HTTP Request Headers（`WebApi.getHeader`）

| Header 名稱 | 來源與內容說明 |
| :--- | :--- |
| `token` | 由 `ProfileData.getToken()` 取得目前登入者 JWT / Session Token |
| `time` | 台北時間（`Asia/Taipei`）格式 `yyyyMMddHHmmss` |
| `code` | 將 `time` 與鹽值字串 `"eeit8910venom"` 透過雜湊工具類別（`Lzzrv`，內部呼叫 `java.security.MessageDigest`）運算後轉小寫 |
| `deviceId` | 裝置識別碼 |
| `lang` | 語系設定：`zh-TW` 或 `en-US` |
| `recaptchaToken` | Google reCAPTCHA 驗證 Token（`com.google.android.recaptcha`） |
| `version` | App 版本識別字串 `"2.2.6-756"` |
| `model` | 裝置型號（`Build.MANUFACTURER` + `Build.MODEL`） |

> 註：呼叫 TDX Deep Link 驗證 API 時，另使用重載的 `getHeader(Context, int)` 傳入桌機版 `User-Agent` 與 `API-KEY`（讀取 `SPKEY_API_KEY`）。

---

## 二、所有使用到的 API 完整清冊

主網域為 `https://www.trc.com.tw/tra-tip-web/ptr/`（除特別標註外，以下路徑皆以此為前綴）。

### 2.1 系統初始化、全域參數與離線資料

| 方法 (`WebApi`) | 路徑 / 完整 URL | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appVerifyAppTime` | `verifyAppTime` | `VerifyAppTimeInput` (`userAppTime`) / `BaseResult` | 校驗 App 與伺服器時間 |
| `versionUpdateNotice` | `versionUpdateNotice` | `BaseInput` / `VersionUpdateNoticeData$Output` | 檢查版本更新與是否強制更新 (`forcedUpdate`) |
| `getCommons` | `commons` | `CommonsInput` (`version`) / `CommonsResult` | 取得車種 (`trnClass`)、票種 (`psgrType`)、預售天數 (`bookTktMinDays`/`MaxDays`)、自由座開放日期 |
| `appDefParam` | `defParam` | `BaseInput` / `DefParamResult` | 取得功能開關與業務規則（Google Pay/Apple Pay、國旅卡、商務艙/便當、會員點數/折價券、退換票時限、最後訂票時間等） |
| `appAllStation` | `allStation` | `BaseInput` / `StationResult` | 取得完整車站與支線列表 |
| `appStation` | `station` | `BaseInput` / `StationResult` | 取得可用車站資訊 |
| `appBikeStation` | `bikeStation` | `BikeStationData$Input` (`depDate`) / `BikeStationData$Output` | 查詢兩鐵（自行車）可停靠車站 |
| `appZipCode` | `zipcode` | `BaseInput` / 縣市郵遞區號資料 | 取得郵遞區號與行政區資料 |
| `appMbrCode` | `mbrCode` | `BaseInput` / `MbrCodeData$Output` | 取得會員學歷、國籍、職業、語系對照表 |
| `appDonateCode` | `donateCode` | `BaseInput` / `DonateCodeData$Output` | 取得電子發票愛心碼/捐贈碼列表 |
| `appGetOfflineDataVersion` | `getOfflineDataVersion` | `BaseInput` / `OfflineDataVersionResult` | 檢查離線資料版號與檔案大小 |
| `appGetOfflineData` | `download/offlineData.zip` | `GET`/下載 ZIP | 下載離線時刻表與票價資料包（匯入 `traOffline.db`） |
| `appQueryCommonInfo` | `queryCommonInfo` | `QueryCommonInfoInput` (`infoId`) / `QueryCommonInfoResult` | 查詢系統說明/公告文案 |
| `appQueryDiscountInfo` | `queryDiscountInfo` | `QueryDiscountInfoData$Input` / `Output` | 查詢指定車次/區間的大學生/早鳥優惠資訊 |
| `appMobileLogData` | `mobileLogData` | `MobileLogData$Input` / `Output` | 上傳裝置與除錯日誌 |
| `appMobileLogDataSub` | `mobileLogDataSub` | `String` / `BaseResult` | 上傳補充日誌 |

### 2.2 會員帳號、驗證與推播偏好

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appLogin` | `pts111/login` | `LoginData$Input` (`uid`, `pwd`, `remember`) / `LoginData$Output` (`jwt`, `mbrId`, `deviceId`, ...) | 會員登入並取得 JWT |
| `appLogout` | `pts161/logout` | `BaseInput` / `BaseResult` | 會員登出 |
| `appRegDevice` | `pts111/regDevice` | `RegDeviceInput` (`mbrId`, `msgDeviceType`, `regId`) / `BaseResult` | 註冊 FCM 推播裝置 Token |
| `resetPwd` | `pts111/resetPwd` | `ResetPwdData$Input` / `BaseResult` | 忘記密碼重設 |
| `deleteMemberAccount` | `pts111/deleteMemberAccount` | `DeleteMemberAccountInput` / `DeleteMemberAccountResult` | 刪除會員帳號 |
| `appQueryTermsOfService` | `pts113/queryTermsOfService` | `BaseInput` / `QueryTermsOfServiceResult` | 查詢服務條款 |
| `appQueryConsent` | `pts113/queryConsent` | `BaseInput` / `QueryConsentResult` | 查詢個資同意書 |
| `appSendVerifyCode` | `pts113/sendVerifyCode` | `SendVerifyCodeInput` / `BaseResult` | 發送簡訊/Email 驗證碼 |
| `checkCaptchaCode` | `pts113/checkCaptchaCode` | `CheckCaptchaCodeData$Input` / `BaseResult` | 檢核驗證碼 |
| `appReg` | `pts113/reg` | `RegData$Input` / `BaseResult` | 新會員註冊 |
| `appMbrInfo` | `pts161/query/mbrinfo` | `MbrInfoInput` (`mbrId`) / `MbrInfoResult` | 查詢會員資料、等級與點數摘要 |
| `appMbrIndoEdit` | `pts161/edit/mbrinfo` | `MbrInfoEditInput` / `BaseResult` | 修改會員個人資料 |
| `appResetMbrPwd` | `pts161/resetMbrPwd` | `ResetMbrPwdInput` (`oldPwd`, `newPwd`) / `BaseResult` | 變更會員密碼 |
| `appMbrPoint` | `pts161/query/mbrPoint` | `MbrPointInput` (`activePage`, `queryRange`) / `MbrPointResult` | 查詢會員點數明細紀錄 |
| `appMbrNewsNotify` | `pts162/query/mbrNewsNotify/%s` | `BaseInput` / `MbrNewsNotifyResult` | 分頁查詢會員通知訊息 |
| `appMbrNewsNotifyCnt` | `pts162/query/mbrNewsNotifyCnt` | `BaseInput` / `MbrNewsNotifyCntResult` | 查詢未讀通知數量 |
| `appMbrNewsNotifyDtl` | `pts162/query/mbrNewsNotifyDtl` | `MbrNewsNotifyDtlInput` / 通知明細 | 查詢單則會員通知詳情 |
| `queryTakePreference` | `pts166/query/takePreference` | `QueryTakePreferenceInput` / `QueryTakePreferenceResult` | 查詢常用搭乘時段/車次偏好 |
| `addTakePreferenceTime` | `pts166/add/takePreferenceTime` | `AddTakePreferenceTimeInput` / `BaseResult` | 新增常用乘車時段偏好 |
| `addTakePreferenceTrnNo` | `pts166/add/takePreferenceTrnNo` | `AddTakePreferenceTrnNoInput` / `BaseResult` | 新增常用車次偏好 |
| `deleteTakePreference` | `pts166/delete/takePreference` | `DeleteTakePreferenceInput` / `BaseResult` | 刪除乘車偏好 |
| `appQueryPushPrefer` | `pts168/query/pushPrefer` | `QueryPushPreferInput` / `QueryPushPreferResult` | 查詢推播通知開關設定 (`pushPrefer01`~`10`) |
| `appUpdatePushPrefer` | `pts168/update/pushPrefer` | `UpdatePushPreferInput` / `BaseResult` | 更新推播偏好設定 |

### 2.3 時刻表、車次動態、車站與最新消息

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appQueryByNomalNew` | `pts133/queryByNomalNew` | `QueryByNomalNewInput` / `QueryByNomalNewResult` | 依起訖站、日期、時段與篩選條件查詢列車時刻 |
| `appQueryByTrainNo` | `pts134/queryByTrainNo` | `QueryByTrainNoInput` / `QueryByTrainNoResult` | 依車次代碼查詢列車即時/停靠資訊 |
| `appQryTrnBySta` | `pts142/qryTrnBySta` | `QryTrnByStaInput` / `QryTrnByStaResult` | 查詢指定車站順行/逆行列車動態 |
| `appQryTrnBySta2` | `pts142/qryTrnBySta2` | `QryTrnBySta2input` / `QryTrnBySta2Result` | 依方向分頁查詢車站列車動態 |
| `appQryTraTransfer` | `pts142/qryTransfer` | `QryTraTransferInput` / `QryTraTransferResult` | 查詢車站周邊轉乘資訊 |
| `appQryTransfer` | `pts143/qryTransfer` | `QryTransferInput` / `QryTransferResult` | 查詢跨車次台鐵轉乘方案 |
| `appQryStaInfo` | `pts142/qryStaInfo` | `QryStaInfoInput` / `QryStaInfoResult` | 查詢車站地址、經緯度、電話、設施與平面圖 |
| `appQryWeather` | `pts142/qryWeather` | `QryWeatherInput` / `QryWeatherResult` | 查詢車站當地天氣預報 |
| `appQueryNews` | `pts145/queryNews` | `QueryNewsResultData$Input` / `Output` | 查詢最新消息列表 |
| `appQueryNewsDtl` | `pts145/queryNewsDtl` | `QueryNewsDtlInput` / `QueryNewsDtlResult` | 查詢最新消息詳細內容與附件 |
| `appQueryPopUpNews` | `pts145/queryPopUpNews` | `QueryPopUpNewsResultData$Input` / `Output` | 查詢首頁/時刻表/訂票頁彈窗公告 |
| `appQueryBlock` | `pts145/queryBlock` | `BaseInput` / `QueryBlockResult` | 查詢路線營運阻斷/災害通報 |

### 2.4 訂票、選位、票種/便當、優惠與候補

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appQryTktOrderUpperLimit` | `pts131/queryTktOrderUpperLimitQty` | `QryTktOrderUpperLimitInput` / `QryTktOrderUpperLimitResult` | 查詢單日/單次訂票張數上限 (`tktOrderUpperLimitQty`) |
| `appQrySeatTimeAndTrnNo` | `pts131/qryseat/time`<br>`pts131/qryseat/trnno` | `QrySeatTimeAndTrnNoInput` / `QrySeatTimeAndTrnNoResult` | 依「時段/車種」(`trnClass`) 或「指定車次」查詢可訂座位車次與票價 |
| `appTktOrderNormal` | `pts131/tktOrderNormal`<br>`pts131/tktOrderBicycle` | JSON String（或 `TktOrderBicycleInput`） / `TktOrderNormalResult` | 送出一般車票 / 騰雲座艙 / 兩鐵列車訂票請求 |
| `queryRemainingBicycleSeat` | `pts123/queryRemainingBicycleSeat` | `QueryRemainingBicycleSeatData` / 剩餘車位結果 | 查詢兩鐵剩餘自行車位 |
| `appQryPsgrTypeAndBento` | `pts131/qryPsgrTypeAndBento` | `QryPsgrTypeAndBentoInput` / `QryPsgrTypeAndBentoResult` | 查詢訂單可用的乘客身分票種與便當供應資訊 |
| `appQryPsgrTypPriceAndBento` | `pts131/qryPsgrTypPriceAndBento` | `QryPsgrTypeRequest` (JSON) / `QryPsgrTypPriceAndBentoData$Output` | 查詢各身分票種對各座位種類之票價與便當明細 |
| `appBentoParam` | `bentoParam` | `BaseInput` / `BentoParamResult` | 查詢每張票最多可加購便當數量 (`maxQtyPerSeat`) |
| `appTktAndBento` | `pts131/update/tktAndBento` | JSON String / `TktAndBentoResult` | 更新訂單內各張車票的票種、證件號、便當與發票載具 |
| `appTktAndBentoBonusPoint` | `pts131/update/tktAndBento/bonusPoint` | `TktAndBentoBonusPointData$Input` / `Output` | 以會員點數折抵並更新票種/便當 |
| `appQuerySeatTable` | `pts131/querySeatTable` | `QuerySeatTableInput` / `QuerySeatTableResult` | 查詢車廂座位圖（主要用於騰雲座艙/商務車廂選位） |
| `appChangeBusinessSeat` | `pts131/changeBusinessSeat` | `ChangeBusinessSeatInput` / `ChangeBusinessSeatResult` | 變更商務車廂/騰雲座艙座位 (`newCarNo`, `newSeatNo`) |
| `appGetTrnAvailableBzMeals` | `pts131/getTrnAvailableBzMeals` | `GetTrnAvailableBzMealsInput` / `GetTrnAvailableBzMealsResult` | 查詢騰雲座艙可選專屬餐點/飲品 |
| `appAddBzTktMeals` | `pts131/addBzTktMeals` | `AddBzTktMealsInput` / `AddBzTktMealsResult` | 設定/新增騰雲座艙餐點 |
| `appMbrDisPoint` | `pts131/cal/mbrDisPoint` | JSON String / `DisPointResult` | 查詢會員可用於本筆訂單之點數與上限 |
| `appCalUsePoint` | `pts131/cal/usePoint` | JSON String / 點數計算結果 | 試算使用會員點數折抵後的金額 |
| `appCouponQuery` | `pts131/coupon/query` | JSON String / `CouponQueryResult` | 查詢本筆訂單可用電子折價券 |
| `appApplyMatch` | `pts135/applyMatch` | `ApplyMatchInput` / `ApplyMatchResult` | 申請媒合候補車票 |
| `appQryMatchInfo` | `pts135/qryMatchInfo` | `QryMatchInfoInput` / `QryMatchInfoResult` | 查詢候補媒合申請紀錄 |
| `appCancelMatch` | `pts135/cancelMatch` | `CancelMatchInput` / `CancelMatchResult` | 取消候補媒合申請 |

### 2.5 觀光 / 聯運 / 周遊套票

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `qryJointItem` | `pts132/qryJointItem` | `BaseInput` / `QueryJoinItemResult` | 查詢高鐵/客運聯運商品 |
| `qryJointPassTktDtl` | `pts132/qryJointPassTktDtl` | `QryJointPassTktDtlObj$Input` / `Output` | 查詢聯運/周遊券明細與票價 |
| `qryPassItem` | `pts132/qryPassItem` | `BaseInput` / 周遊券列表 | 查詢鐵路周遊券/Pass 商品 |
| `qryTourCat` | `pts132/qryTourCat` | `{}` / `QueryTourCatResult` | 查詢郵輪式列車/觀光票券分類 |
| `qryTourItem` | `pts132/qryTourItem` | `QueryTourItemObj$Input` / `Output` | 查詢觀光套票商品明細 |

### 2.6 訂單查詢、付款結帳、線上換票、退票與證明下載

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appQryPendingTkt` | `pts122/qryPendingTkt` | `QryPendingTktInput` (`customerId`) / `QryPendingTktResult` | 查詢待付款/未取票訂單 |
| `appQryTktOrderDetail` | `pts123/qryTktOrderDetail` | `QryTktOrderDetailInput` (`customerId`, `tktOrderNo`, `tktRecNo`) / `QryTktOrderDetailResult` | 查詢單筆訂票訂單明細 (`TicketRecordResultData`) |
| `appQryBothOrderDetail` | `pts123/qryBothOrderDetail` | `QryBothOrderDetailInput` (`customerId`, `tktRecNo`) / `QryBothOrderDetailResult` | 查詢去回程雙筆訂單明細 |
| `appQueryTktOrderBySta` | `pts123/queryTktOrderBySta` | `QueryTktOrderByStaInput` / `QueryTktOrderByStaResult` | 依起訖站與訂票日查詢訂單 |
| `queryOrderHistory` | `pts163/qryMemTktOrder` | `QueryOrderHistoryData$Input` / `Output` | 查詢會員歷史訂票紀錄 |
| `queryOrderHistoryDetail` | `pts163/qryTktOrderDetail` | `QueryOrderHistoryDetailData$Input` / `Output` | 查詢歷史訂單明細 |
| `appCheckOut` | `pts125/checkOut` | `CheckOutInput` (`authResURL`, `payWay`, `paymentData`, `tktOrderDtl`) / `CheckOutResult` | 發起結帳交易（信用卡 / 國旅卡 / Google Pay） |
| *(WebView 導轉)* | `pts125/postToBnak` | Query Params (`CheckOutResult.postDataList`) | 銀行 3D 驗證頁面跳轉（原 API 路徑拼寫為 `postToBnak`） |
| *(Callback URL)* | `pts125/updateTxStatus` | 傳入 `CheckOutInput.authResURL` | 銀行驗證完成後更新交易狀態之回呼網址 |
| `appOrderOnlineExchange` | `pts131/tktOrderOnlineExchange` | `TktOrderOnlineExchangeData$Input` / `Output` | 線上換票預約新車次 |
| `appExchangeFare` | `pts126/cal/exchangeFare` | JSON String / `ExchangeFareResult` | 試算換票手續費與票價差額（舊版/一般） |
| `appCalculateExchange` | `pts126/calculateExchange` | `CalculateExchange$Input` / `Output` | 試算線上換票差額、便當差額與點數差額 |
| `appExchangeTicket` | `pts126/exchangeTicket`<br>`pts126/exchangeTicketByApplePay` | `ExchangeTicketInput` / 換票結果 | 執行換票付款 |
| `appExecuteExchange` | `pts126/executeExchange`<br>`pts126/executeExchangeByApplePay` | `ExecuteExchange$Input` / `ExecuteExchange$Output` | 執行線上換票付款與差額結算 |
| `appAddExchangeConfirmRecords` | `pts126/addExchangeConfirmRecords` | `List<AddExchangeConfirmRecordsData$Input>` / `BaseResult` | 上傳線上換票確認紀錄 |
| `appQueryExchangeRecordList` | `pts126/queryExchangeRecordList` | `QueryExchangeRecordListData$Input` / `Output` | 查詢車票換票紀錄 |
| `appCancelOrder` | `pts128/cancelOrder` | `CancelOrderInput` (`bentoOrderStatus`, `customerId`, `tktOrderNo`) / `BaseResult` | 取消尚未付款之訂票紀錄 |
| `appCalRefundFare` | `pts129/calRefundFare` | JSON String / `CalRefundFareResult` | 試算退票手續費與應退金額 |
| `appRefundTkt` | `pts129/refundTkt` | `RefundTktInput` / 退票結果 | 執行退票作業 |
| `downloadPurchaseProof` | `https://www.trc.com.tw/tra-tip-web/tip/tip001/tip115/purchaseDownload/` | `PurchaseDownloadData$Input` (`pid`, `recNo`, `exchangeProve`) / PDF | 下載購票/換票證明 PDF |

### 2.7 行動取票、分票與驗票紀錄

| 方法 (`WebApi`) | 路徑 | Input / Output 類別 | 用途 |
| :--- | :--- | :--- | :--- |
| `appDistriAndFetchTkt` | `pts127/distriAndFetchTkt` | `DistriAndFetchTktInput` (`customerId`, `fetchTktSeatId`, `tktRecNo`) / `DistriAndFetchTktResult` | 產出分票連結 (`ticketToken`) 或直接取票 |
| `appRegainFetchTkt` | `pts127/regainFetchTkt` | `RegainFetchTktInput` (`customerId`, `tktRecNo`) / `RegainFetchTktResult` | 收回已分出但尚未被領取之分票 |
| `appQuery` | `pts124/query` | `QueryInput` (`tktRecNo`, `tktToken`) / `QueryResult` | 查詢分票/取票連結對應的車票狀態 |
| `appFetchDistributedTkt` | `pts124/fetchDistributedTkt` | `FetchDistributedTktInput` / `FetchDistributedTktResult` | 領取他人分發的電子車票 |
| `appCheckDeviceIdAndSyncFetchTkt` | `pts124/checkDeviceIdAndSyncFetchTkt` | `List<CheckDeviceIdAndSyncFetchTktData$Input>` / `Output` | 檢查裝置 ID 並同步已領取車票（換機或重裝回復） |
| `appSyncFetchTkt` | `pts124/syncFetchTkt` | `List<SyncFetchTktInput>` / 同步結果 | 同步行動車票最新狀態（含動態 QR / 車票狀態） |
| `appAddFetchTktRecords` | `pts124/addFetchTktRecords` | `List<AddFetchTktRecordsData$Input>` / `BaseResult` | 回報手機端取票與儲存至本地加密 DB 成功紀錄 |
| `appQueryValidTktInfo` | `pts124/queryValidTktInfo` | `QueryValidTktInfoData$Input` (`tktNo`) / `Output` | 查詢票號是否有效與黑名單狀態 |
| `appQueryTktCheckRecord` | `pts124/queryTktCheckRecord` | `QueryTktCheckRecordData$Input` (`tktNo`) / `Output` | 查詢閘門進/出站驗票紀錄 |

### 2.8 外部整合與其他路徑

| 方法 / 模組 | 完整 URL | 用途 |
| :--- | :--- | :--- |
| `WebApi.verifyDeeplinkToken` | `https://tdx.transportdata.tw/maas-common/trip/api/v1/booking/deeplink/verifytoken?token=%s&agency=TRA` | 驗證 TDX MaaS 外部 Deep Link 導流 Token |
| `WebApi.callMainUrl` | `https://www.trc.com.tw/tra-tip-web` | 主站連線/健康檢查探測 |
| 客服 WebChat | `https://tcscenter.railway.gov.tw/webchat/`<br>`https://tcscenter.trc.com.tw/webchat/` | 內嵌線上客服對話網頁 |
| 問題回報頁 | `https://www.railway.gov.tw/tra-tip-web/adr/about-feedback` | 意見回饋頁面 |
| Google reCAPTCHA v3 | `https://www.recaptcha.net/recaptcha/api3`（`/mlg`, `/mri`, `/mrr`） | SDK 自動發送行為驗證並產出 `recaptchaToken` |

---

## 三、完整訂票流程（End-to-End Pipeline）

以下流程依據 `StartActivity`、`MainActivity` 及訂票/選票種/結帳/取票各頁面類別（經 R8/防護混淆後之 `Lb/access100;`、`Lb/setEnabledChangedCallbackactivity_release;`、`Lb/onRetainNonConfigurationInstance;`、`Lb/createFullyDrawnExecutor;`、`Lb/onRequestPermissionsResult;`、`Lb/onSaveInstanceState;`、`Lb/onMultiWindowModeChanged;`、`Lb/getSupportActionBar;` 等）之實際呼叫順序彙整。

```mermaid
flowchart TD
    S0["0. 啟動與初始化 (StartActivity / MainActivity)<br/>commons, defParam, verifyAppTime, station, offlineData.zip"] --> S1
    S1["1. 查車次與餘票<br/>pts131/queryTktOrderUpperLimitQty<br/>pts131/qryseat/time 或 pts131/qryseat/trnno"]
    S1 -->|有座位| S2["2. 送出訂票請求<br/>pts131/tktOrderNormal 或 tktOrderBicycle"]
    S1 -->|無座位 - 申請候補| M1["候補媒合: pts135/applyMatch"]
    S2 --> S3["3. 設定身分票種與便當/餐點<br/>pts131/bentoParam<br/>pts131/qryPsgrTypeAndBento / qryPsgrTypPriceAndBento<br/>pts131/update/tktAndBento (或 /bonusPoint)"]
    S3 -->|騰雲座艙選位與專屬餐點| S3B["選位與餐點:<br/>pts131/querySeatTable -> changeBusinessSeat<br/>pts131/getTrnAvailableBzMeals -> addBzTktMeals"]
    S3 --> S4["4. 會員折抵試算 - 選用<br/>pts131/cal/mbrDisPoint -> cal/usePoint<br/>pts131/coupon/query"]
    S3B --> S4
    S4 --> S5["5. 結帳付款<br/>pts125/checkOut (PAYWAY2 / PAYWAY16 / PAYWAY32 Google Pay)"]
    S5 -->|postBank = true| S5B["銀行 3D 驗證 WebView<br/>導向 pts125/postToBnak<br/>回呼 pts125/updateTxStatus"]
    S5 -->|postBank = false 直接授權完成| S6
    S5B --> S6["6. 行動取票 / 分票 / 本地保存<br/>pts127/distriAndFetchTkt -> pts124/addFetchTktRecords<br/>寫入 SQLCipher 加密資料庫 tra.db (LocalTickets)"]
    S6 --> S7["7. 乘車與售後管理<br/>進站驗票同步: pts124/syncFetchTkt<br/>換票: pts131/tktOrderOnlineExchange -> pts126/calculateExchange -> executeExchange<br/>退票: pts129/calRefundFare -> refundTkt / 未付款取消: pts128/cancelOrder"]
```

### 各階段詳細實作說明

#### 階段 0：App 啟動與基礎資料同步
1. `StartActivity` 啟動時呼叫 `WebApi.getCommons` 與 `WebApi.appDefParam`，取得各車種預售範圍、票種代碼以及遠端功能開關（如 `ENABLE_GOOGLE_PAY`、`ENABLE_MEM_DISCOUNT`、`ENABLE_MEM_COUPON`、`ENABLE_BUSINESS_SEAT`、`APP_LAST_BOOKING_TIME` 等）。
2. `MainActivity` 啟動後同步檢查：
   - 時間與版本：`appVerifyAppTime`、`versionUpdateNotice`
   - 車站與基礎代碼：`appAllStation`、`appStation`、`appZipCode`、`appMbrCode`、`appDonateCode`
   - 離線資料庫：`appGetOfflineDataVersion` 比對版號後下載 `offlineData.zip` 更新 `AppOfflineDatabase`（`traOffline.db`）
   - 若已登入或有本機紀錄，呼叫 `appQryPendingTkt`、`appQryTktOrderDetail` 同步待付款/有效訂單，並註冊 FCM（`appRegDevice`）。

#### 階段 1：條件輸入、可訂張數檢查與班次檢索
1. 使用者選擇起訖站（支援 `assets/stationMap/stationMap.html` WebView 路網圖透過 `window.JSInterface.getResultDataCallback` 回傳站碼）、乘車日期、單程/去回程、一般/商務車廂（`BUSINESS_CAR`）/兩鐵（`BICYCLE_TRAIN`）、張數與座位偏好（`NONE` / `TABLE` / `AISLE` / `WINDOW`）。
2. 呼叫 `appQryTktOrderUpperLimit`（`pts131/queryTktOrderUpperLimitQty`）取得該日單次訂票張數上限。
3. 依查詢模式呼叫 `appQrySeatTimeAndTrnNo`：
   - 依傳入的查詢類型參數（如 `"trnClass"` 判斷）在 `pts131/qryseat/trnno` 與 `pts131/qryseat/time` 之間切換（傳入 `QrySeatTimeAndTrnNoInput`）。
   - 回傳 `QrySeatTimeAndTrnNoResult$DataBean` 列表，包含 `ptrTransferList`（直達或轉乘段車次）、票價、早鳥/大學生優惠標記（`earlyBirdTkt` / `collegeStudentTKt`）與餘票狀態。
4. 若無剩餘座位且符合資格，使用者可改走候補流程，呼叫 `appApplyMatch`（`pts135/applyMatch`）登記自動媒合。

#### 階段 2：建立訂票訂單（佔位）
1. 在確認班次頁面（`Lb/access100;` / `Lb/setEnabledChangedCallbackactivity_release;`）填寫訂票人證件號（`customerId`、`custIdType`）並組裝為 `QrySeatTimeAndTrnNoResult$DataBean`（去回程則傳入兩筆並包含 `goData` / `returnTrainNoList`）。
2. 呼叫 `WebApi.appTktOrderNormal`：
   - 若為一般車次或騰雲座艙，送出至 `pts131/tktOrderNormal`。
   - 若為 `BICYCLE_TRAIN`（兩鐵列車），送出至 `pts131/tktOrderBicycle`。
3. 伺服器回傳 `TktOrderNormalResult`（內含 `TicketRecordResultData`，關鍵欄位包括：`tktRecNo` 電腦代碼、`tktOrderNo` 訂單編號、`limitPayDate` 付款期限、`ptrSeatDetailList` 每張座位明細、以及 `bentoOrderResult`）。

#### 階段 3：身分票種、便當加購與騰雲座艙選位/餐點
1. 進入票種與便當設定頁（`Lb/onRetainNonConfigurationInstance;` -> `Lb/createFullyDrawnExecutor;`）：
   - 呼叫 `appBentoParam`（`bentoParam`）確認每張車票便當加購上限。
   - 呼叫 `appQryPsgrTypeAndBento`（`pts131/qryPsgrTypeAndBento`）與 `appQryPsgrTypPriceAndBento`（`pts131/qryPsgrTypPriceAndBento`）取得可選乘客身分（全票、孩童、敬老、愛心、大學生等）及可供應便當項目。
2. 使用者選擇各座位的身分票種（若需實名/愛心證號則填寫 `certNo`/`certTypeCode`）、加購便當、以及發票/捐贈碼（`invType`、`invBan`、`invVehiclesNo`、`donationNo`）後：
   - 一般情況呼叫 `appTktAndBento`（`pts131/update/tktAndBento`）。
   - 若涉及點數或特定業務狀態（`TktAndBentoBonusPointData`），呼叫 `appTktAndBentoBonusPoint`（`pts131/update/tktAndBento/bonusPoint`）。
3. 若為**騰雲座艙（商務車廂）**：
   - 可先以 `appQuerySeatTable`（`pts131/querySeatTable`）取得車廂座位圖並以 `appChangeBusinessSeat`（`pts131/changeBusinessSeat`）換位。
   - 透過 `appGetTrnAvailableBzMeals`（`pts131/getTrnAvailableBzMeals`）查詢專屬餐飲，並呼叫 `appAddBzTktMeals`（`pts131/addBzTktMeals`）綁定餐點。

#### 階段 4：會員點數與折價券折抵（選用）
1. 在付款明細確認頁，若登入會員且啟用折抵功能：
   - 呼叫 `appMbrDisPoint`（`pts131/cal/mbrDisPoint`）查詢可用點數與可折抵上限。
   - 呼叫 `appCalUsePoint`（`pts131/cal/usePoint`）即時試算折抵後應付金額。
   - 呼叫 `appCouponQuery`（`pts131/coupon/query`）查詢並套用可用的電子折價券。

#### 階段 5：結帳與金流授權（`Lb/onMultiWindowModeChanged;`）
1. 進入付款頁面後先檢查 `limitPayDate` 是否逾時，並透過 `appMbrInfo` 確認會員狀態。
2. 依使用者選擇的付款方式組裝 `CheckOutInput`：
   - **`PAYWAY2`**：一般線上信用卡付款。
   - **`PAYWAY16`**：另一線上記帳/卡別付款方式（對應國旅卡等金流參數，回應支援 `twTravelStatus`、`twZipCode`、`twcardSdate`/`twcardEdate`）。
   - **`PAYWAY32`**：**Google Pay**，先透過 `PaymentsClient`（`com.google.android.gms.wallet`）喚起 Google Pay 取得 `PaymentData`，解析 `PaymentGoogleModel.paymentMethodData.tokenizationData.token` 後作為 `paymentData` 傳入。
   - 固定傳入 `authResURL = "https://www.trc.com.tw/tra-tip-web/ptr/pts125/updateTxStatus"`，並帶入訂單明細 `tktOrderDtl`。
3. 呼叫 `WebApi.appCheckOut`（`pts125/checkOut`）取得 `CheckOutResult$DataBean`：
   - 若 `postBank == true`：App 以 `postDataList`（`parameterName`/`parameterValue`）組裝 `https://www.trc.com.tw/tra-tip-web/ptr/pts125/postToBnak`（或依回傳 `action`）於 WebView 開啟銀行 3D 驗證流程，驗證結束後導回 `updateTxStatus` 並更新訂單狀態。
   - 若無須跳轉銀行頁且授權成功（`success` / `successful == true`），即完成付款。
4. 若付款尚未進行而使用者欲放棄訂位，可呼叫 `appCancelOrder`（`pts128/cancelOrder`）取消訂單。

#### 階段 6：行動取票、分票與加密儲存
1. 付款完成後，於取票/分票流程呼叫 `appDistriAndFetchTkt`（`pts127/distriAndFetchTkt`）：
   - 取票成功取得車票核心資訊（`TicketInfo` 含 `tktNo`、`qrCode`、`ticketToken`、`seatNo`、`carNo` 等）。
   - 若為分票給親友，產生分票憑證；對方透過 `appQuery`（`pts124/query`）確認後以 `appFetchDistributedTkt`（`pts124/fetchDistributedTkt`）領取；未領取前原訂票人可用 `appRegainFetchTkt`（`pts127/regainFetchTkt`）收回。
2. 手機端將車票寫入由 **SQLCipher** 加密保護的本地 Room 資料庫 `AppDatabase`（`tra.db` 的 `LocalTickets` 資料表）與 `AppDeviceDatabase`（`device.db`）後，呼叫 `appAddFetchTktRecords`（`pts124/addFetchTktRecords`，帶入 `isSaveSuccess`、`fetchResult`、`deviceId` 等）向後端回報取票存證完成。
3. 乘車前開啟行動車票時，會透過 `appCheckDeviceIdAndSyncFetchTkt` / `appSyncFetchTkt`（`pts124/syncFetchTkt`）與 `appQueryValidTktInfo`（`pts124/queryValidTktInfo`）確保票證與動態驗證碼有效，同時啟用系統截圖偵測（`DETECT_SCREEN_CAPTURE`）與防覆蓋視窗保護（`HIDE_OVERLAY_WINDOWS`）。

#### 階段 7：售後變更（線上換票、退票與購票證明）
- **線上換票**：`appOrderOnlineExchange`（`pts131/tktOrderOnlineExchange`）預約新車次 $\rightarrow$ `appCalculateExchange`（`pts126/calculateExchange`）試算差額與手續費 $\rightarrow$ `appExecuteExchange`（`pts126/executeExchange` 或 `ByApplePay`）付款差額（若 `postBank == true` 同樣經由 `pts125/updateTxStatus` 回呼） $\rightarrow$ `appAddExchangeConfirmRecords`（`pts126/addExchangeConfirmRecords`）確認完成。
- **線上退票**：`appCalRefundFare`（`pts129/calRefundFare`）試算退票扣款與退款金額 $\rightarrow$ `appRefundTkt`（`pts129/refundTkt`）執行退票。
- **購票證明**：呼叫 `downloadPurchaseProof` 下載 `tip/tip001/tip115/purchaseDownload/` 之 PDF 憑證。
