select batch_id,status,purpose,date_from,date_to,started_at,completed_at,metadata
from tradingweb_events.crawl_batch
where batch_id like '20260606_204955-full-market-%'
order by batch_id;

select batch_id,endpoint,status,count(*) as tasks,coalesce(sum(rows_written),0) as rows_written
from tradingweb_events.crawl_task
where batch_id like '20260606_204955-full-market-%'
group by batch_id,endpoint,status
order by batch_id,endpoint,status;
