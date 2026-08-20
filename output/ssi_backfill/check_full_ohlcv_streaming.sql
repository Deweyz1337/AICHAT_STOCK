select batch_id,status,purpose,metadata
from tradingweb_events.crawl_batch
where batch_id='20260606_204955-full-market-ohlcv';

select status,count(*) as tasks,coalesce(sum(rows_written),0) as rows_written
from tradingweb_events.crawl_task
where batch_id='20260606_204955-full-market-ohlcv'
group by status
order by status;

select error_kind,count(*) as tasks
from tradingweb_events.crawl_task
where batch_id='20260606_204955-full-market-ohlcv'
  and status <> 'completed'
group by error_kind
order by tasks desc;
