# Tổng quan về TradingAgents

Repo này chứa mã nguồn của **TradingAgents**, một framework giao dịch tài chính tự động sử dụng đa tác vụ (Multi-Agent) dựa trên các Mô hình Ngôn ngữ Lớn (LLM) như GPT, Claude, Gemini, DeepSeek, v.v.

## Các chức năng chính
1. **Phân tích Đa chiều (Analyst Team):**
   - **Fundamentals Analyst:** Phân tích các chỉ số tài chính cơ bản của công ty.
   - **Sentiment Analyst:** Đánh giá tâm lý thị trường thông qua tin tức, mạng xã hội (StockTwits, Reddit).
   - **News Analyst:** Theo dõi tin tức toàn cầu và các chỉ số kinh tế vĩ mô.
   - **Technical Analyst:** Sử dụng các chỉ báo kỹ thuật (MACD, RSI) để dự báo biến động giá.

2. **Nghiên cứu & Tranh luận (Researcher Team):**
   - Các mô hình đóng vai trò ủng hộ (bullish) và phản đối (bearish) để tranh luận về các quyết định, nhằm cân bằng giữa cơ hội lợi nhuận và rủi ro.

3. **Ra quyết định Giao dịch (Trader Agent):**
   - Tổng hợp báo cáo từ các nhà phân tích và nghiên cứu để đưa ra quyết định giao dịch (thời điểm và quy mô giao dịch).

4. **Quản lý Rủi ro & Danh mục đầu tư (Risk Management & Portfolio Manager):**
   - Đánh giá rủi ro của danh mục đầu tư dựa trên biến động thị trường và tính thanh khoản.
   - Quản lý danh mục (Portfolio Manager) phê duyệt hoặc từ chối đề xuất giao dịch từ Trader. Nếu được phê duyệt, lệnh sẽ được thực thi trên sàn giao dịch mô phỏng.

5. **Ghi nhớ và Phản tư (Persistence & Reflection):**
   - Lưu lại lịch sử các quyết định giao dịch vào file (ví dụ: `~/.tradingagents/memory/trading_memory.md`).
   - Tự động đánh giá kết quả sau mỗi giao dịch và rút ra bài học kinh nghiệm để cải thiện hiệu suất cho các lần sau.
   - Hỗ trợ lưu trạng thái (checkpoint) để có thể khôi phục quá trình nếu bị gián đoạn.

## Cách hoạt động
- Dự án được xây dựng dựa trên kiến trúc đồ thị của **LangGraph**, tạo ra một luồng xử lý thông tin liền mạch qua các Agent chuyên biệt.
- **Cách sử dụng:**
  - **Qua dòng lệnh (CLI):** Có thể khởi chạy giao diện tương tác bằng lệnh `tradingagents` hoặc `python -m cli.main`. Tại đây bạn có thể chọn mã cổ phiếu/crypto, ngày phân tích, mô hình LLM và độ sâu nghiên cứu.
  - **Qua Python Module:** Có thể nhúng trực tiếp vào mã nguồn Python của bạn thông qua class `TradingAgentsGraph`. Gọi hàm `propagate("TICKER", "YYYY-MM-DD")` để nhận kết quả phân tích và quyết định cuối cùng.
- **Nguồn dữ liệu & Cấu hình:** Framework có thể tự động điều hướng mã chứng khoán (như thị trường Mỹ, Hong Kong, Nhật, Crypto...). Yêu cầu các khóa API (API keys) cho các dịch vụ LLM (OpenAI, Anthropic, Google, v.v.) và cung cấp dữ liệu thị trường (như Alpha Vantage).
