-- Find crawl_run table
SELECT schemaname, tablename FROM pg_tables WHERE tablename LIKE '%crawl%' OR tablename LIKE '%run%' ORDER BY schemaname, tablename;
