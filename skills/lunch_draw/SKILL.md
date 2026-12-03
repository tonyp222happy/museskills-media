# 搖lunch筒隨機午餐抽籤

## 抽一間午餐餐廳

- 用家冇畀地址嗰陣，問佢攞一個香港地址；佢提到黑名單地方嗰陣，問佢要排除邊啲餐廳名。
- 用 skill folder 入面 `scripts/lunch_draw.py` 呢個 helper script，傳入地址；用家講明要幾多間，就傳 `--limit`。
- 等 script 行完，讀咗佢嘅 JSON 輸出先答。
- Script 失敗嗰陣，唔好作一個餐廳名出嚟，要話畀用家聽公開資料暫時攞唔到，叫佢遲啲再試。
- 持牌紀錄只可以當候選，唔可以當係餐廳而家有開嘅證明；步行時間要講明係估算。
- 呢個做法對過私人搖lunch筒 bot 嘅 source 嚟核實。Helper script 喺 2026-11-08 用真實 CSDI API 測過 10 個地址：9 個合格，1 個（中環德輔道中 100 號）因為定位解錯街而唔合格，已經用以下修正修好；重測 10 個全合格。Script 加咗 `, 香港` 呢個地址寫法，係 bot 本身冇嘅，因為齋寫屋苑名可以撞到新加坡同名地方。仲加咗冇空格同去門牌號碼嘅寫法，同埋一個 sanity check：定位結果一定要有輸入嗰條路名（德輔道），唔係就唔用，試下一個。因為 Nominatim 試過將中環德輔道中 100 號解做 100 Queen's Road Central；唔合格嘅結果會跳過，唔會用。

## 呈現結果

- 每間餐廳 show 餐廳名、距離（米）、預計步行分鐘，同埋 Foodpanda 搜尋連結。
- 講明呢個係附近持牌食肆隨機抽出嚟嘅名單，唔係排名，唔係食評。
- 用家想再睇多啲，畀佢再抽一次，排除已經 show 過嘅餐廳。
- 保持簡短，Foodpanda 連結放喺每個餐廳名隔籬，等用家自己去睇即時餐牌、價錢同營業時間。

## 可用 connectors

- 用 `muse.connector_search` 搵其他 connectors，用 `muse.skill_search` 搵相關 skills。
- 如果呢度冇啱用嘅，上網搵一個有維護嘅 API 或者 MCP server，用 [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md) 嚟 set up，或者自己起一個 custom connector。

## 網站

- [CSDI Geoportal](https://portal.csdi.gov.hk/geoportal/)：持牌食肆圖層背後嘅官方空間資料目錄。
- [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)：地理編碼每秒一個請求嘅上限，同埋佢跟嘅識別規則。

## 想要更好結果嘅做法

- 用家講明菜式或者飲食要求嗰陣，逐個名對過之後再抽，排除唔啱嘅；講明篩選只係盡力而為，因為牌照紀錄冇菜式呢個欄位。
- 地址係大廈或者商場名，齋用名搵唔到嗰陣，改用佢嘅街地址去定位。
