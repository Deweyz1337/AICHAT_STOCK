# Tích hợp TradingAgents vào PostgreSQL VPS (CLAW Database)

Bản đồ chỉnh sửa chi tiết dựa trên phân tích toàn bộ codebase TradingAgents.

## Tổng quan Kiến trúc hiện tại

TradingAgents có **3 tầng** cần chỉnh sửa để tích hợp với PostgreSQL:

```
Tầng 1: DATA LAYER          → Thay Yahoo Finance / Alpha Vantage bằng CLAW DB
Tầng 2: CHECKPOINT/MEMORY   → Thay SQLite / File Markdown bằng PostgreSQL
Tầng 3: CONFIG LAYER        → Thêm data_vendor "claw" vào hệ thống cấu hình
```

---

## Tầng 1: Data Layer — Thêm CLAW vendor vào dataflows

> [!IMPORTANT]
> Đây là tầng QUAN TRỌNG NHẤT. Kiến trúc hiện tại của TradingAgents đã được thiết kế sẵn theo dạng **pluggable vendor** — bạn chỉ cần viết các hàm "adapter" và đăng ký vào `VENDOR_METHODS`, không cần sửa logic agent.

### Cách hoạt động hiện tại
- Tools (ví dụ `get_fundamentals`) gọi `route_to_vendor("get_fundamentals", ticker, date)`
- `route_to_vendor` tra cứu cấu hình `data_vendors.fundamental_data` → tìm vendor (ví dụ: `"yfinance"`)
- Gọi đến hàm implementation tương ứng: `get_yfinance_fundamentals(ticker, date)`

### Cần làm: Tạo file adapter mới cho CLAW

#### [NEW] `tradingagents/dataflows/claw_adapter.py`

File này sẽ chứa các hàm adapter kết nối CLAW PostgreSQL database, trả về cùng format mà TradingAgents đang mong đợi:

```python
# Danh sách hàm cần viết trong file này:

# 1. get_claw_stock_data(ticker, curr_date)       → OHLCV data
#    Tương ứng: fetch_daily_candles() trong TRADINGWEB
#
# 2. get_claw_fundamentals(ticker, curr_date)      → P/E, P/B, ROE, EPS...
#    Tương ứng: fetch_fundamental_analysis() trong TRADINGWEB
#
# 3. get_claw_balance_sheet(ticker, freq, curr_date) → Bảng cân đối kế toán
#    Tương ứng: fetch_financial_reports(type='CDKT') trong TRADINGWEB
#
# 4. get_claw_cashflow(ticker, freq, curr_date)     → Lưu chuyển tiền tệ
#    Tương ứng: fetch_financial_reports(type='LCTT') trong TRADINGWEB
#
# 5. get_claw_income_statement(ticker, freq, curr_date) → Kết quả kinh doanh
#    Tương ứng: fetch_financial_reports(type='KQKD') trong TRADINGWEB
#
# 6. get_claw_indicators(ticker, curr_date)         → RSI, MACD, Bollinger...
#    Cần tính toán từ daily_candles hoặc dùng thư viện stockstats
#
# Mỗi hàm cần nhận (ticker, ...) và trả về str (report dạng text)
```

Kết nối database sử dụng `psycopg2` trực tiếp (không phụ thuộc Django ORM):

```python
import psycopg2
from psycopg2.extras import RealDictCursor

# Connection string trỏ đến VPS PostgreSQL
CLAW_DB_URL = os.getenv("CLAW_DATABASE_URL", "postgresql://user:pass@vps-ip:5432/openclaw")

def _get_connection():
    return psycopg2.connect(CLAW_DB_URL, cursor_factory=RealDictCursor)
```

---

#### [MODIFY] `tradingagents/dataflows/interface.py`

Cần sửa **3 chỗ** trong file này:

**Chỗ 1 (dòng ~3-13):** Thêm import cho CLAW adapter
```diff
+from .claw_adapter import (
+    get_claw_stock_data,
+    get_claw_fundamentals,
+    get_claw_balance_sheet,
+    get_claw_cashflow,
+    get_claw_income_statement,
+    get_claw_indicators,
+)
```

**Chỗ 2 (dòng ~80-85):** Thêm "claw" vào danh sách vendor
```diff
 VENDOR_LIST = [
     "yfinance",
     "fred",
     "polymarket",
     "alpha_vantage",
+    "claw",
 ]
```

**Chỗ 3 (dòng ~95-143):** Đăng ký các hàm CLAW vào `VENDOR_METHODS`
```diff
 VENDOR_METHODS = {
     "get_stock_data": {
         "alpha_vantage": get_alpha_vantage_stock,
         "yfinance": get_YFin_data_online,
+        "claw": get_claw_stock_data,
     },
     "get_indicators": {
         "alpha_vantage": get_alpha_vantage_indicator,
         "yfinance": get_stock_stats_indicators_window,
+        "claw": get_claw_indicators,
     },
     "get_fundamentals": {
         "alpha_vantage": get_alpha_vantage_fundamentals,
         "yfinance": get_yfinance_fundamentals,
+        "claw": get_claw_fundamentals,
     },
     "get_balance_sheet": {
         "alpha_vantage": get_alpha_vantage_balance_sheet,
         "yfinance": get_yfinance_balance_sheet,
+        "claw": get_claw_balance_sheet,
     },
     "get_cashflow": {
         "alpha_vantage": get_alpha_vantage_cashflow,
         "yfinance": get_yfinance_cashflow,
+        "claw": get_claw_cashflow,
     },
     "get_income_statement": {
         "alpha_vantage": get_alpha_vantage_income_statement,
         "yfinance": get_yfinance_income_statement,
+        "claw": get_claw_income_statement,
     },
 }
```

---

#### [MODIFY] `tradingagents/default_config.py`

Thêm cấu hình cho thị trường VN (dòng ~133-140):

```diff
 "data_vendors": {
-    "core_stock_apis": "yfinance",
-    "technical_indicators": "yfinance",
-    "fundamental_data": "yfinance",
-    "news_data": "yfinance",
+    "core_stock_apis": "claw",          # hoặc "claw,yfinance" để fallback
+    "technical_indicators": "claw",
+    "fundamental_data": "claw",
+    "news_data": "yfinance",            # CLAW chưa có tin tức → giữ yfinance
     "macro_data": "fred",
     "prediction_markets": "polymarket",
 },
```

Thêm benchmark cho VN market (dòng ~152-163):

```diff
 "benchmark_map": {
+    ".VN": "^VNINDEX",     # Vietnam (VN-Index)
     ".NS":  "^NSEI",
     ...
 },
```

---

## Tầng 2: Checkpoint & Memory — Thay SQLite/File bằng PostgreSQL

### Hiện trạng

| Component | Hiện tại | Vấn đề |
|---|---|---|
| **Checkpoint** (resume crashed run) | SQLite file per ticker (`checkpointer.py`) | Không chia sẻ được giữa các Celery Worker, không hỗ trợ multi-user |
| **Memory Log** (reflection/learning) | Markdown file (`memory.py`) | Ghi file tĩnh, xung đột khi multi-user |
| **State Log** (kết quả phân tích) | JSON file (`trading_graph.py:_log_state`) | Ghi file tĩnh |

### Cần làm

#### [MODIFY] `tradingagents/graph/checkpointer.py` — Thay SQLite bằng PostgresSaver

```diff
-from langgraph.checkpoint.sqlite import SqliteSaver
+from langgraph.checkpoint.postgres import PostgresSaver
+from psycopg_pool import ConnectionPool
+from psycopg.rows import dict_row

+CHECKPOINT_DB_URL = os.getenv("CHECKPOINT_DATABASE_URL", "postgresql://...")
+_pool = ConnectionPool(conninfo=CHECKPOINT_DB_URL, kwargs={"autocommit": True, "row_factory": dict_row})

 @contextmanager
-def get_checkpointer(data_dir, ticker):
-    db = _db_path(data_dir, ticker)
-    conn = sqlite3.connect(str(db))
-    try:
-        saver = SqliteSaver(conn)
-        saver.setup()
-        yield saver
-    finally:
-        conn.close()
+def get_checkpointer(data_dir=None, ticker=None):
+    """PostgresSaver dùng chung connection pool, không cần file riêng."""
+    saver = PostgresSaver(conn=_pool)
+    saver.setup()
+    yield saver
```

#### [MODIFY] `tradingagents/agents/utils/memory.py` — Thay file Markdown bằng PostgreSQL table

Thay đổi `TradingMemoryLog` để đọc/ghi vào bảng PostgreSQL thay vì file markdown:

```sql
-- Bảng mới cần tạo trên VPS
CREATE TABLE trading_memory_log (
    id SERIAL PRIMARY KEY,
    user_id UUID,                         -- Isolation theo user
    ticker VARCHAR(20) NOT NULL,
    trade_date DATE NOT NULL,
    rating VARCHAR(20),
    decision TEXT,
    status VARCHAR(20) DEFAULT 'pending', -- 'pending' hoặc 'resolved'
    raw_return FLOAT,
    alpha_return FLOAT,
    holding_days INT,
    reflection TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    resolved_at TIMESTAMPTZ,
    UNIQUE(user_id, ticker, trade_date)   -- Idempotency
);
```

#### [MODIFY] `tradingagents/graph/trading_graph.py` — Sửa `_log_state` & `propagate`

**`_log_state` (dòng ~484-524):** Thay ghi JSON file bằng ghi vào PostgreSQL table:
```sql
CREATE TABLE analysis_results (
    id SERIAL PRIMARY KEY,
    user_id UUID,
    ticker VARCHAR(20),
    trade_date DATE,
    final_state JSONB,          -- Toàn bộ state dict
    final_decision TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

**`propagate` (dòng ~362-401):** Thay `get_checkpointer(data_cache_dir, ticker)` bằng `get_checkpointer()` (không cần data_dir nữa vì dùng PostgreSQL).

---

## Tầng 3: Config Layer — Thêm cấu hình cho VN market

#### [MODIFY] `tradingagents/default_config.py`

Thêm các config keys mới:

```python
# PostgreSQL connections
"claw_database_url": os.getenv("CLAW_DATABASE_URL", ""),
"checkpoint_database_url": os.getenv("CHECKPOINT_DATABASE_URL", ""),

# VN market specific
"vn_market_mode": False,        # Khi True, sử dụng CLAW cho tất cả data
"output_language": "Vietnamese", # Mặc định tiếng Việt cho VN market
```

#### [MODIFY] `tradingagents/dataflows/config.py`

Không cần sửa cấu trúc — hệ thống `set_config()` / `get_config()` đã hoạt động generic. Chỉ cần lưu ý: **phải gọi `set_config()` trong mỗi Celery Worker process với config riêng cho từng user**.

---

## Mapping chi tiết: CLAW queries → TradingAgents tools

| TradingAgents Tool | Vendor hiện tại | CLAW Query tương ứng | Ghi chú |
|---|---|---|---|
| `get_stock_data(ticker, date)` | `y_finance.get_YFin_data_online` | `fetch_daily_candles(ticker, params)` | OHLCV trực tiếp |
| `get_indicators(ticker, date)` | `stockstats_utils.get_stock_stats_indicators_window` | Tính từ `fetch_daily_candles` + thư viện `stockstats` | Cần tính toán thêm |
| `get_fundamentals(ticker, date)` | `y_finance.get_yfinance_fundamentals` | `fetch_fundamental_analysis(ticker, params)` | Mapping trực tiếp |
| `get_balance_sheet(ticker, freq, date)` | `y_finance.get_yfinance_balance_sheet` | `fetch_financial_reports(type='CDKT')` | Mapping trực tiếp |
| `get_cashflow(ticker, freq, date)` | `y_finance.get_yfinance_cashflow` | `fetch_financial_reports(type='LCTT')` | Mapping trực tiếp |
| `get_income_statement(ticker, freq, date)` | `y_finance.get_yfinance_income_statement` | `fetch_financial_reports(type='KQKD')` | Mapping trực tiếp |
| `get_news(ticker, date)` | `yfinance_news.get_news_yfinance` | **Không có trong CLAW** | Giữ yfinance hoặc viết crawler riêng |
| `get_global_news(date)` | `yfinance_news.get_global_news_yfinance` | **Không có trong CLAW** | Giữ yfinance |
| `get_insider_transactions(ticker, date)` | `y_finance.get_yfinance_insider_transactions` | `fetch_company_events(ticker)` | Mapping gần đúng |
| `get_macro_indicators(date)` | `fred.get_macro_data` | **Không có trong CLAW** | Giữ FRED API |
| `get_prediction_markets(date)` | `polymarket.get_prediction_markets` | **Không có trong CLAW** | Giữ Polymarket |

---

## Tổng hợp: Danh sách File cần chỉnh sửa

| # | Tầng | File | Hành động | Mức độ |
|---|---|---|---|---|
| 1 | Data | `tradingagents/dataflows/claw_adapter.py` | **TẠO MỚI** — 6 hàm adapter | ⭐⭐⭐⭐⭐ Lớn nhất |
| 2 | Data | `tradingagents/dataflows/interface.py` | Sửa 3 chỗ (import, VENDOR_LIST, VENDOR_METHODS) | ⭐⭐ Nhỏ |
| 3 | Config | `tradingagents/default_config.py` | Thêm config keys + sửa data_vendors + benchmark_map | ⭐⭐ Nhỏ |
| 4 | Checkpoint | `tradingagents/graph/checkpointer.py` | Thay SQLite → PostgresSaver | ⭐⭐⭐ Trung bình |
| 5 | Memory | `tradingagents/agents/utils/memory.py` | Thay file Markdown → PostgreSQL table | ⭐⭐⭐⭐ Lớn |
| 6 | Graph | `tradingagents/graph/trading_graph.py` | Sửa `_log_state`, `propagate`, `_fetch_returns` | ⭐⭐⭐ Trung bình |
| 7 | DB | SQL Migration script | **TẠO MỚI** — 3 bảng PostgreSQL | ⭐⭐ Nhỏ |
| 8 | Observability | `tradingagents/observability.py` | **TẠO MỚI** — Langfuse callback factory | ⭐⭐ Nhỏ |
| 9 | Celery | `TRADINGWEB/backend/tasks/ai_analysis.py` | **TẠO MỚI** — Celery task gọi TradingAgents | ⭐⭐⭐ Trung bình |
| 10 | API | `TRADINGWEB/backend/api/ai_views.py` | **TẠO MỚI** — Django API endpoint | ⭐⭐ Nhỏ |

---

## Tầng 4: Observability — Langfuse Self-hosted (Cost Tracking per User)

### Tại sao cần Langfuse?

TradingAgents gọi LLM **rất nhiều lần** trong 1 pipeline:
- 4 Analyst agents (mỗi agent gọi LLM 1-3 lần qua tools)
- 2+ vòng Bull/Bear debate (2 LLM call/vòng)
- 3+ vòng Risk debate (3 LLM call/vòng)
- Research Manager, Trader, Portfolio Manager (3 LLM call, dùng `deep_think_llm` — model đắt nhất)

**Ước tính: 15-25 LLM calls / 1 lần phân tích.** Với multi-user, cần biết chính xác:
- User A tốn bao nhiêu tiền tháng này?
- Model nào tốn nhất? (deep_think vs quick_think)
- Agent nào tốn nhất? (debate rounds chiếm bao nhiêu %?)

### Langfuse tích hợp vào TradingAgents như thế nào?

**Tin tốt:** TradingAgents đã có sẵn `callbacks` parameter trong `TradingAgentsGraph.__init__()` (dòng 73). Langfuse cung cấp `CallbackHandler` tương thích LangChain — chỉ cần truyền vào, không sửa logic agent.

#### [NEW] `tradingagents/observability.py`

```python
"""Langfuse integration for TradingAgents cost tracking."""

import os
from langfuse.callback import CallbackHandler as LangfuseCallbackHandler

def create_langfuse_handler(
    user_id: str,
    session_id: str = None,
    ticker: str = None,
    trace_name: str = None,
) -> LangfuseCallbackHandler:
    """Factory tạo Langfuse callback handler cho mỗi user/session.

    Args:
        user_id: UUID của user trên TRADINGWEB (bắt buộc — dùng để tính billing)
        session_id: ID của phiên phân tích (grouping nhiều traces)
        ticker: Mã cổ phiếu đang phân tích (metadata)
        trace_name: Tên trace (mặc định: "TradingAgents-{ticker}")

    Returns:
        LangfuseCallbackHandler có thể truyền vào TradingAgentsGraph(callbacks=[...])
    """
    return LangfuseCallbackHandler(
        # Kết nối Langfuse self-hosted trên VPS
        public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
        secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
        host=os.getenv("LANGFUSE_HOST", "http://localhost:3000"),
        # Metadata per-user
        user_id=user_id,
        session_id=session_id or f"{user_id}-{ticker}",
        trace_name=trace_name or f"TradingAgents-{ticker}",
        metadata={
            "ticker": ticker,
            "source": "TRADINGWEB",
        },
    )
```

### Cách sử dụng trong Celery Worker

```python
# TRADINGWEB/backend/tasks/ai_analysis.py

from celery import shared_task
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.observability import create_langfuse_handler

@shared_task(bind=True, acks_late=True, reject_on_worker_lost=True)
def run_ai_analysis(self, user_id: str, ticker: str, trade_date: str):
    """Celery task chạy TradingAgents pipeline cho 1 user."""

    # 1. Tạo Langfuse handler cho user này
    langfuse_handler = create_langfuse_handler(
        user_id=user_id,
        ticker=ticker,
    )

    # 2. Cấu hình TradingAgents với CLAW vendor + Langfuse
    config = {
        "data_vendors": {
            "core_stock_apis": "claw",
            "technical_indicators": "claw",
            "fundamental_data": "claw",
            "news_data": "yfinance",        # CLAW chưa có tin tức
            "macro_data": "fred",
            "prediction_markets": "polymarket",
        },
        "llm_provider": "openai",
        "deep_think_llm": "gpt-5.5",
        "quick_think_llm": "gpt-5.4-mini",
        "output_language": "Vietnamese",
        "checkpoint_enabled": True,
    }

    # 3. Chạy pipeline với Langfuse tracking
    ta = TradingAgentsGraph(
        config=config,
        callbacks=[langfuse_handler],       # <-- Langfuse gắn ở đây
    )
    final_state, decision = ta.propagate(ticker, trade_date)

    # 4. Flush traces trước khi worker kết thúc
    langfuse_handler.flush()

    return {
        "ticker": ticker,
        "decision": decision,
        "final_trade_decision": final_state["final_trade_decision"],
    }
```

### Langfuse Self-hosted trên VPS — Docker Compose

```yaml
# docker-compose.langfuse.yml — thêm vào cạnh TRADINGWEB
services:
  langfuse:
    image: langfuse/langfuse:latest
    ports:
      - "3000:3000"
    environment:
      DATABASE_URL: "postgresql://langfuse_user:password@db:5432/langfuse"
      NEXTAUTH_SECRET: "your-secret-key"
      NEXTAUTH_URL: "http://your-vps-ip:3000"
      SALT: "your-salt"
    depends_on:
      - db

  # Dùng chung PostgreSQL của TRADINGWEB hoặc tạo DB riêng cho Langfuse
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: langfuse
      POSTGRES_USER: langfuse_user
      POSTGRES_PASSWORD: password
    volumes:
      - langfuse_data:/var/lib/postgresql/data

volumes:
  langfuse_data:
```

### Langfuse Dashboard cho phép xem gì?

Sau khi tích hợp, trên Langfuse Dashboard (http://your-vps:3000) sẽ có:

| Metric | Mô tả | Ứng dụng |
|---|---|---|
| **Cost per User** | Chi phí API tổng cộng cho mỗi `user_id` | Billing, gói dịch vụ |
| **Cost per Model** | So sánh chi phí `gpt-5.5` vs `gpt-5.4-mini` | Tối ưu chi phí |
| **Latency per Agent** | Thời gian mỗi agent (Market, Sentiment, Bull, Bear...) | Tìm bottleneck |
| **Token Usage** | Input/output tokens theo trace | Tối ưu prompt |
| **Traces Timeline** | Xem từng bước phân tích theo thời gian | Debug agent suy luận sai |
| **Cost per Ticker** | Chi phí phân tích từng mã (VNM tốn hơn HPG?) | Pricing per analysis |

---

## Tầng 5: Celery Integration Layer — Kết nối TRADINGWEB ↔ TradingAgents

### Mô hình tổng thể

```
Khách hàng (TRADINGWEB React)
    ↓  POST /api/ai/analyze/
Django API View (ai_views.py)
    ↓  run_ai_analysis.delay(user_id, ticker, date)
Redis Broker
    ↓
Celery Worker (prefork, process riêng)
    ↓  TradingAgentsGraph(config=..., callbacks=[langfuse])
    ↓  ta.propagate(ticker, date)
    ↓
PostgreSQL (3 bảng: analysis_results, trading_memory_log, langfuse)
    ↓
Django API View  →  React Frontend (hiển thị kết quả)
```

#### [NEW] `TRADINGWEB/backend/api/ai_views.py`

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from backend.tasks.ai_analysis import run_ai_analysis

class AnalyzeStockView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ticker = request.data.get("ticker")      # "VNM", "HPG", ...
        trade_date = request.data.get("date")     # "2026-07-07"

        # Dispatch Celery task
        task = run_ai_analysis.delay(
            user_id=str(request.user.id),
            ticker=ticker,
            trade_date=trade_date,
        )

        return Response({
            "task_id": task.id,
            "status": "processing",
            "message": f"Đang phân tích {ticker}..."
        })


class AnalysisStatusView(APIView):
    """Polling endpoint — client gọi mỗi 5 giây để kiểm tra tiến độ."""
    permission_classes = [IsAuthenticated]

    def get(self, request, task_id):
        from celery.result import AsyncResult
        result = AsyncResult(task_id)

        if result.state == "PENDING":
            return Response({"status": "pending"})
        elif result.state == "SUCCESS":
            return Response({"status": "completed", "data": result.result})
        elif result.state == "FAILURE":
            return Response({"status": "failed", "error": str(result.result)})
        else:
            return Response({"status": result.state})
```

---

## Open Questions

> [!IMPORTANT]
> **Q1:** CLAW database có cho phép kết nối từ bên ngoài Django ORM không? Nếu TradingAgents chạy trong Celery Worker (cùng VPS với TRADINGWEB), nó có thể dùng Django ORM trực tiếp (import `clawdata.queries`) thay vì phải viết `psycopg2` raw SQL. Điều này sẽ **giảm đáng kể** công sức viết `claw_adapter.py`.

> [!IMPORTANT]
> **Q2:** Bạn muốn giữ khả năng chạy TradingAgents cho thị trường quốc tế (US stocks) bên cạnh VN market, hay chỉ tập trung 100% vào VN?

> [!WARNING]
> **Q3:** Tin tức (News) và dữ liệu vĩ mô (Macro) cho thị trường VN hiện **không có trong CLAW**. Bạn có nguồn tin tức nào khác (crawler, API tin tức VN) hay chấp nhận dùng tin tức tiếng Anh từ Yahoo Finance cho giai đoạn đầu?

> [!NOTE]
> **Q4:** Langfuse self-hosted cần một PostgreSQL database riêng (hoặc schema riêng trong cùng cluster). Bạn muốn dùng chung PostgreSQL cluster của TRADINGWEB (tạo thêm database `langfuse`) hay chạy container DB riêng?

## Verification Plan

### Automated Tests
```bash
# Test CLAW adapter kết nối thành công
python -m pytest tests/test_claw_adapter.py -v

# Test Langfuse integration
python -c "
from tradingagents.observability import create_langfuse_handler
handler = create_langfuse_handler(user_id='test-user', ticker='VNM')
print('Langfuse handler created:', handler)
"

# Test Celery task dispatch
python -c "
from backend.tasks.ai_analysis import run_ai_analysis
result = run_ai_analysis.delay('test-user', 'VNM', '2026-07-01')
print('Task ID:', result.id)
"

# Test integration: chạy full pipeline với vendor "claw"
python -c "
from tradingagents.graph.trading_graph import TradingAgentsGraph
config = {..., 'data_vendors': {'core_stock_apis': 'claw', ...}}
ta = TradingAgentsGraph(config=config)
state, decision = ta.propagate('VNM', '2026-07-01')
print(decision)
"
```

### Manual Verification
- Kiểm tra dữ liệu trả về từ CLAW adapter có format đúng cho agent đọc
- So sánh kết quả phân tích VNM (CLAW) vs AAPL (yfinance) để đảm bảo pipeline hoạt động đúng
- Kiểm tra PostgresSaver checkpoint: crash giữa chừng → resume thành công
- Kiểm tra Langfuse Dashboard: xem cost per user, traces timeline hiển thị đúng
- Kiểm tra Celery task: POST `/api/ai/analyze/` → polling status → nhận kết quả
