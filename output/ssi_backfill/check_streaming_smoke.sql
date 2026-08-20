select batch_id,status,purpose,metadata
from tradingweb_events.crawl_batch
where batch_id='20260606-streaming-smoke-ohlcv';

select status,count(*) as tasks,coalesce(sum(rows_written),0) as rows_written
from tradingweb_events.crawl_task
where batch_id='20260606-streaming-smoke-ohlcv'
group by status
order by status;
