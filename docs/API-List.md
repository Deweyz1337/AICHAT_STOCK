# KB Securities API endpoints used in this repo

This is a pragmatic list of endpoints referenced in the codebase (not a complete KB API list).

## Stock list
- GET `https://kbbuddywts.kbsec.com.vn/iis-server/investment/stock/search/data`

## Stock info + ISS snapshot
- GET `https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/info/{ticker}`
- POST `https://kbbuddywts.kbsec.com.vn/iis-server/investment/stock/iss`

## Daily candles
- GET `https://kbbuddywts.kbsec.com.vn/iis-server/investment/stocks/{ticker}/data_day`
  - Params: `sdate` (dd-mm-yyyy), `edate` (dd-mm-yyyy)

## Ownership / subsidiaries / shareholders
- GET `https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/profile/{ticker}`

## Financial reports
- POST `https://kbbuddywts.kbsec.com.vn/sas/kbsv-stock-data-store/stock/finance-info`
- POST `https://kbbuddywts.kbsec.com.vn/sas/kbsv-stock-data-store/stock/ctkh-info`

## Exchange rates (external)
- GET `https://v6.exchangerate-api.com/v6/{API_KEY}/latest/VND`
