$factorIssues = Import-Csv output\ssi_backfill\audit_after_full_repair_v1\audit_factor_dry_run.csv |
  Where-Object { $_.classification -ne 'chain_blocked_by_later_manual' }
$headers = @{
  'User-Agent' = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125 Safari/537.36'
  'Origin' = 'https://trading.vietcap.com.vn'
  'Referer' = 'https://trading.vietcap.com.vn/'
}
$rows = foreach ($issue in $factorIssues) {
  $symbol = $issue.symbol
  $target = [datetime]::ParseExact($issue.exright_date, 'yyyy-MM-dd', $null)
  $from = $target.AddDays(-3).ToString('yyyyMMdd')
  $to = $target.AddDays(3).ToString('yyyyMMdd')
  $vcUrl = "https://iq.vietcap.com.vn/api/iq-insight-service/v2/events?toDate=$to&fromDate=$from&page=0&size=1000&tickers=$symbol&eventCodes=DIV%2CISS"
  $absUrl = "https://api.pro.abs.vn/v1/stock/stock/right-offering/details?symbol=$symbol&fromDate=&toDate=&pageNumber=1&pageSize=100&caType="
  $vcEvents = @()
  $absEvents = @()
  $vcError = $null
  $absError = $null
  try {
    $vc = Invoke-RestMethod -Uri $vcUrl -Headers $headers -TimeoutSec 20
    $vcEvents = @($vc.data.content)
  } catch {
    $vcError = $_.Exception.Message
  }
  try {
    $abs = Invoke-RestMethod -Uri $absUrl -TimeoutSec 20
    $absEvents = @($abs.data.data | Where-Object {
      $_.exDate -eq $target.ToString('dd/MM/yyyy') -or
      $_.reportDate -eq $target.ToString('dd/MM/yyyy') -or
      $_.reportDate -eq $target.AddDays(1).ToString('dd/MM/yyyy')
    })
  } catch {
    $absError = $_.Exception.Message
  }
  [pscustomobject]@{
    symbol = $symbol
    date = $issue.exright_date
    classification = $issue.classification
    reason = $issue.reason
    ssi_titles = $issue.event_titles
    vietcap_count = $vcEvents.Count
    vietcap_error = $vcError
    vietcap_events = ($vcEvents | ConvertTo-Json -Compress -Depth 6)
    abs_count = $absEvents.Count
    abs_error = $absError
    abs_events = ($absEvents | ConvertTo-Json -Compress -Depth 6)
  }
}
$rows | Export-Csv output\ssi_backfill\provider_match_factor_issues_20260607.csv -NoTypeInformation -Encoding UTF8
$rows | ConvertTo-Json -Depth 8 | Set-Content output\ssi_backfill\provider_match_factor_issues_20260607.json -Encoding UTF8
$rows | Select-Object symbol,date,classification,vietcap_count,abs_count,reason | Format-Table -AutoSize
