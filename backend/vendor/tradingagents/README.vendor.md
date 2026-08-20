# Vendored TradingAgents

This directory contains the TradingWeb-owned TradingAgents integration package.
Production imports this package from `/opt/tradingweb/backend/vendor/tradingagents`.

Rules:
- Do not deploy a separate `/opt/tradingagents` checkout for customer AI analysis.
- Keep TradingWeb-specific CLAW, VN market, and prefetched-news behavior here.
- Keep RSS/news ingestion in `backend/aiagents/news_sources.py`; this package only renders prefetched rows from config.
- Do not read a separate `.env` from this package for customer runs.
- Do not fetch RSS/news directly from this package for VN customer runs.
- Do not write customer result artifacts under `backend/vendor/tradingagents`.
- When refreshing from the upstream TradingAgents donor repo, review diffs before replacing local integration changes.
