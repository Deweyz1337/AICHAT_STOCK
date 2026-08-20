# Mobile Web UI Audit - 2026-07-03

## Tóm tắt điều hành

Giao diện desktop hiện đã có nền tảng tốt và không cần thay đổi lớn. Mobile web có thể cải thiện độc lập bằng cách giới hạn thay đổi trong breakpoint dưới `md` (`max-width: 767px`) và các nhánh `useIsMobile()`. Codebase đã có một số điểm tựa tốt: `TerminalLayout` dùng `MobileBottomTabs` cho mobile, `MarketPage` có danh sách cột riêng cho mobile, nhiều bảng snapshot đã ẩn bớt cột bằng `hidden sm/md/lg`, và một số dropdown đã có bottom sheet.

Tuy nhiên, trải nghiệm mobile hiện vẫn chủ yếu là "desktop thu nhỏ": nhiều bảng vẫn yêu cầu kéo ngang, nhiều filter dùng grid nhiều cột, nhiều thao tác dựa vào hover/tooltip, thanh điều hướng dưới có quá nhiều tab, và chart workspace chưa có chế độ thao tác mobile riêng. Đây là lý do mobile có cảm giác kém và thiếu chức năng dù desktop ổn.

Kết luận: nên triển khai một lớp mobile UI riêng cho các workflow chính, không sửa desktop layout. Ưu tiên làm theo từng màn hình: navigation shell, Market/Screener, Company chart/detail, Statistics, sau đó Big Snapshot/Policy/Macro.

## Phạm vi audit

Đã rà soát các khu vực chính:

- App shell: `frontend/src/App.tsx`, `frontend/src/components/layout/TerminalLayout.tsx`, `TerminalHeader.tsx`, `MobileBottomTabs.tsx`.
- Bảng dữ liệu chung: `frontend/src/components/screener/StockTable.tsx`.
- Market và Screener: `frontend/src/pages/MarketPage.tsx`, `Screener.tsx`, filter dropdowns.
- Company detail/chart: `frontend/src/pages/CompanyDetail.tsx`, `TechnicalChartWorkspace.tsx`.
- Statistics: `StatisticsPage.tsx`, `FootprintTab`, `FactorICTab`, `MoneyFlowTab`, `MicrostructureTab`, `DerivativesTab`.
- Snapshot/Policy/Macro: `BigSnapshotPage.tsx`, `components/snapshot/*`, `PolicyPage.tsx`, `MacroPage.tsx`.

Audit này là code-level audit, chưa chạy visual regression bằng mobile viewport thực tế.

## Hiện trạng tốt

### 1. Có ranh giới mobile/desktop rõ ràng

`useIsMobile()` đang dùng breakpoint `(max-width: 767px)`, khớp với Tailwind `md`. Đây là nền tảng tốt để sửa mobile mà không đụng desktop.

### 2. App shell đã tách mobile navigation

`TerminalLayout` hiển thị `StatusBar` trên desktop và `MobileBottomTabs` trên mobile. Điều này cho phép thay bottom nav hoặc thêm mobile action bar mà không ảnh hưởng PC.

### 3. MarketPage đã có cấu hình cột riêng cho mobile

`MarketPage` có `defaultVisible: { desktop, mobile }` và storage key riêng:

- `tradingweb-market-columns`
- `tradingweb-market-columns-mobile`

Đây là pattern nên nhân rộng cho `Screener` và các bảng dày dữ liệu khác.

### 4. Một số component đã dùng bottom sheet mobile

`ColumnPickerDropdown` và `RangeFilterDropdown` đã có bottom sheet trên mobile. Đây là hướng đúng cho thao tác chọn nhiều option trên màn hình nhỏ.

### 5. Snapshot đã biết cắt bớt cột theo breakpoint

Các bảng trong `components/snapshot/*` đã dùng `hidden sm:table-cell`, `hidden md:table-cell`, `hidden lg:table-cell`. Điều này giúp giảm vỡ layout, dù vẫn cần nâng cấp thành layout đọc tự nhiên hơn.

## Vấn đề chính

### P0 - Mobile bottom navigation quá tải

File: `frontend/src/components/layout/MobileBottomTabs.tsx`

Hiện bottom nav chứa 8 tab trong chiều cao `56px`: Market, Company, Screener, Statistics, Macro, Big Snapshot, Policy, About me. Trên mobile, 8 tab khiến:

- Mỗi item quá hẹp.
- Label `text-[10px]` khó đọc.
- Dễ bấm nhầm.
- Không có chỗ cho action theo ngữ cảnh, ví dụ filter, search, column picker, timeframe.

Khuyến nghị:

- Chỉ giữ 4-5 tab chính: Market, Screener, Company/Chart, Statistics, More.
- Đưa Macro, Snapshot, Policy, About vào màn hình/menu `More`.
- Thêm safe-area padding: `pb-[env(safe-area-inset-bottom)]`.
- Tăng chiều cao khả dụng lên khoảng `64px + safe area`.

Rủi ro desktop: thấp, vì component chỉ render với `md:hidden`.

### P0 - StockTable chưa có mobile list/card mode

File: `frontend/src/components/screener/StockTable.tsx`

`StockTable` là component bảng dùng virtualization, grid columns, sticky frozen columns và horizontal scroll. Trên mobile, bảng vẫn hoạt động nhưng trải nghiệm chính là kéo ngang. Điều này không phù hợp cho workflow thị trường/cổ phiếu:

- Người dùng cần xem nhanh ticker, tên, giá trị chính, % thay đổi.
- Các cột quan trọng nằm xa nhau.
- Header và body sync scroll phức tạp trên touch.
- Context menu/right click không phù hợp mobile.
- Tooltip hover gần như không hữu dụng trên touch.

Khuyến nghị:

- Thêm prop hoặc auto mode: `isMobile ? <StockMobileList /> : <DesktopVirtualTable />`.
- Mobile row/card nên hiển thị:
  - Ticker + company + exchange/sector.
  - 1D/5D/YTD hoặc metric đang sort.
  - Market cap, volume/trade value, P/E/P/B/ROE tùy màn hình.
  - Tap mở detail; long press hoặc overflow menu cho watchlist/context actions.
- Giữ `StockTable` desktop nguyên vẹn.

Rủi ro desktop: thấp nếu tách component mobile riêng và chỉ branch bằng `useIsMobile()`.

### P0 - Screener mobile filter dùng lại layout desktop

File: `frontend/src/pages/Screener.tsx`, `frontend/src/components/screener/FilterWorkbench.tsx`

`Screener` đã có mobile filter sheet, nhưng nội dung sheet là `filterWorkbench` desktop. Nhiều row dùng grid cố định như:

- `grid-cols-[24px_minmax(130px,180px)_72px_minmax(0,100px)_88px_minmax(180px,1fr)_88px]`
- `max-lg:grid-cols[...]`

`max-lg` vẫn quá rộng cho mobile 360-430px. Một số dropdown như Index dùng `w-[280px]`, ICB dùng cascade nhiều cột. Kết quả là filter có chức năng nhưng khó thao tác.

Khuyến nghị:

- Tạo `MobileFilterSheet` riêng.
- Category chọn bằng segmented/tabs ngang.
- Mỗi filter là accordion row một cột.
- Slider và min/max input xếp dọc.
- Nút Apply/Reset sticky ở đáy sheet.
- ICB trên mobile chuyển từ cascade columns sang drill-down từng level.

Rủi ro desktop: thấp nếu desktop vẫn dùng `filterWorkbench`.

### P1 - Header mobile thiếu không gian và chức năng điều hướng

File: `frontend/src/components/layout/TerminalHeader.tsx`

Desktop nav đã ẩn bằng `hidden md:flex`, nhưng mobile header vẫn chứa logo, search input, currency, language, user menu trong `h-[40px]`. Search chỉ rộng `80px`, focus mới `140px`, nên khó dùng để nhập mã/tên công ty.

Khuyến nghị:

- Mobile header chỉ giữ logo/ticker search icon/currency-language compact/user.
- Search nên mở full-width overlay hoặc command sheet khi tap icon.
- Không dùng input hẹp cố định trên mobile.
- Cho phép search theo ticker nhanh, gần giống command palette mobile.

Rủi ro desktop: thấp nếu dùng `md:`/`max-md:`.

### P1 - Company chart controls chưa tối ưu touch

File: `frontend/src/pages/CompanyDetail.tsx`, `frontend/src/components/company/chart/TechnicalChartWorkspace.tsx`

Chart có nhiều controls: timeframe, adjusted/unadjusted, indicator toolbar, drawing toolbar, symbol search, chart-only watchlist. Desktop mạnh, nhưng mobile gặp các vấn đề:

- Drawing toolbar dùng hover group để mở menu, không phù hợp touch.
- Chart height có nhánh mobile `340`, nhưng các toolbar phía trên vẫn chiếm nhiều chiều cao.
- Chart-only sidebar ẩn dưới `xl`, nên mobile thiếu watchlist/index selector tương đương.
- Nhiều tab `min-w-[112px]` phải scroll ngang; dùng được nhưng chưa tối ưu.

Khuyến nghị:

- Mobile chart mode nên có bottom action sheet cho indicators/drawing/tools.
- Timeframe là horizontal segmented control, sticky dưới header chart.
- Watchlist/index selector chuyển thành drawer.
- Tắt hoặc gom các công cụ drawing nâng cao trên mobile, chỉ giữ cursor/crosshair/measure/clear.

Rủi ro desktop: thấp nếu giữ toolbar hiện tại cho `!isMobile`.

### P1 - Statistics tab bar và bảng vẫn mang tư duy desktop

File: `frontend/src/pages/StatisticsPage.tsx`, `frontend/src/components/statistics/*`

`StatisticsPage` có tab bar ngang 5 tab, mỗi tab có icon + text. Các tab con chứa nhiều bảng và panel 2 cột chuyển xuống 1 cột ở `xl`, nhưng mobile vẫn có:

- Nhiều bảng full width với horizontal scroll.
- Tooltip/hover trong MoneyFlow/FactorIC.
- Một số panel có chiều cao cứng (`h-[260px]`, `h-[300px]`).
- Tab label có thể bị chật với tiếng Việt/Trung.

Khuyến nghị:

- Mobile Statistics dùng icon-only tab bar với label ngắn hoặc dropdown tab selector.
- Các bảng ranking chuyển thành list row/card.
- Heatmap/Footprint giữ canvas/chart full-width, panel profile chuyển drawer.
- Tooltips touch nên chuyển sang tap-to-pin hoặc detail sheet.

Rủi ro desktop: trung bình nếu sửa trực tiếp tab components; thấp nếu tạo mobile branch trong từng tab.

### P1 - ICBFilterDropdown không có mobile UX riêng

File: `frontend/src/components/screener/ICBFilterDropdown.tsx`

ICB hiện là cascading columns. Trên desktop tốt, nhưng mobile có nguy cơ tràn ngang vì mỗi level có `min-w-[180px] max-w-[220px]`, tối đa 4 cột.

Khuyến nghị:

- Mobile version dùng drill-down:
  - Màn 1: Level 1.
  - Chọn L1 -> màn 2: Level 2.
  - Có breadcrumb/back.
  - Apply/Clear sticky.
- Desktop giữ cascade hiện tại.

Rủi ro desktop: thấp nếu branch theo `useIsMobile()`.

### P2 - Big Snapshot đã responsive nhưng chưa "mobile-native"

File: `frontend/src/pages/BigSnapshotPage.tsx`, `frontend/src/components/snapshot/*`

Snapshot cắt bớt cột bằng breakpoint và dùng `overflow-x-auto`, nên ít vỡ hơn. Tuy nhiên mobile vẫn phải đọc bảng dày:

- Top10MarketCap, ICBL3SectorTable, SectorDetailBlock vẫn là table.
- Một số KPI dùng grid 2 cột tốt, nhưng nhiều bảng cần summary cards.
- Một số section header dùng emoji/icon text có thể không đồng nhất với terminal design.

Khuyến nghị:

- Với mobile, giữ bảng cho dữ liệu ngắn nhưng thêm summary list/card cho Top10 và sector.
- ICB sector nên có compact row: sector, market cap, 1D, YTD, count.
- Range bars/valuation charts cần kiểm tra label không đè nhau ở 360px.

Rủi ro desktop: thấp.

### P2 - PolicyPage mobile khá tốt nhưng detail view cần padding/typography kiểm tra

File: `frontend/src/pages/PolicyPage.tsx`

Policy đã ẩn sidebar trên mobile và có category chips ngang. Đây là pattern tốt. Các điểm cần xem lại:

- Detail view dùng `p-6`; trên mobile có thể hơi rộng, nên dùng `p-4 sm:p-6`.
- Một số text có mojibake trong source/output, cần audit encoding/i18n riêng.
- Timeline item text dài cần đảm bảo line clamp và tap target đủ cao.

Rủi ro desktop: thấp.

### P2 - Macro/heatmap cần audit visual riêng

File: `frontend/src/pages/MacroPage.tsx`

Macro có nhiều heatmap cell, legend, tabs và bảng. Code có nhiều kích thước nhỏ (`text-[10px]`, `h-[24px]`, `h-[28px]`). Cần test thực tế ở 360px/390px để xác định cell nào bị bóp hoặc label tràn.

Khuyến nghị:

- Mobile dùng nhóm indicators theo accordion.
- Heatmap nên có min cell width và scroll ngang có sticky first column.
- Legend nên collapsible.

Rủi ro desktop: thấp nếu chỉ thêm max-md rules.

## Insight bổ sung từ audit rộng hơn

### P0 - Dấu hiệu mojibake/encoding ảnh hưởng niềm tin giao diện

File tiêu biểu:

- `frontend/index.html`
- `frontend/src/pages/Login.tsx`
- `frontend/src/pages/Screener.tsx`
- `frontend/src/components/screener/StockTable.tsx`
- Một số string trong `PolicyPage.tsx`, `CompanyDetail.tsx`, comments/source text cũ.

Quét source cho thấy nhiều chuỗi bị mojibake, ví dụ title/meta trong `index.html` hiển thị dạng `è¶Šè‚¡å°æ½˜`, placeholder password dạng `â€¢â€¢â€¢`, các text tiếng Việt comment/string dạng `Tá»•ng`, `Cáº­p nháº­t`, `KhÃ´ng...`. Một số dữ liệu i18n chính trong `translations.ts` vẫn đúng Unicode, nhưng các chuỗi hard-coded và HTML metadata có vấn đề.

Tác động mobile:

- Mobile screen nhỏ làm text lỗi nổi bật hơn desktop.
- Metadata/title lỗi ảnh hưởng share preview, homescreen shortcut, browser tab và SEO.
- Người dùng dễ hiểu nhầm là app lỗi font hoặc không hỗ trợ tiếng Việt/Trung.

Khuyến nghị:

- Audit toàn bộ hard-coded UI strings, đặc biệt placeholder/error/loading/footer.
- Sửa `index.html` title/meta về Unicode đúng.
- Chuyển mọi text UI còn hard-code sang i18n dictionary.
- Thêm kiểm tra đơn giản trong CI để phát hiện pattern mojibake phổ biến (`Ã`, `Â`, `â€¢`, `Tá»`, `Cáº` trong file UI).

Rủi ro desktop: thấp, nhưng cần cẩn thận không sửa nhầm dữ liệu tiếng Trung/Vietnamese đúng.

### P0 - Các menu hover-only làm mất chức năng trên touch

File tiêu biểu:

- `frontend/src/pages/Login.tsx`
- `frontend/src/pages/Register.tsx`
- `frontend/src/pages/ForgotPassword.tsx`
- `frontend/src/pages/CompanyDetail.tsx`

Login/Register/ForgotPassword dùng language menu bằng `group-hover`. Trên mobile, hover không đáng tin cậy, nên người dùng có thể không đổi được ngôn ngữ. `CompanyDetail` drawing tool menu cũng dùng `group-hover:block`, khiến các nhóm công cụ drawing nâng cao khó hoặc không thể mở bằng touch.

Khuyến nghị:

- Thay hover-only menu bằng controlled open state với click/tap.
- Dùng Radix Dropdown/Popover hoặc component hiện có như pattern trong `TerminalHeader`.
- Với chart drawing tools, mobile dùng bottom sheet thay vì hover flyout.

Rủi ro desktop: thấp nếu vẫn giữ hover style nhưng open state là nguồn sự thật.

### P0 - Mobile viewport/safe-area chưa nhất quán

File tiêu biểu:

- `frontend/index.html`
- `frontend/src/components/layout/TerminalLayout.tsx`
- `frontend/src/components/layout/MobileBottomTabs.tsx`
- `frontend/src/pages/Screener.tsx`
- `frontend/src/pages/CompanyDetail.tsx`

`index.html` đang dùng viewport cơ bản: `width=device-width, initial-scale=1.0`. App shell và nhiều page dùng `h-screen`, `min-h-screen`, `100vh`, hoặc `calc(100vh - ...)`. Trên iOS Safari/Chrome mobile, `100vh` có thể sai khi thanh địa chỉ hiện/ẩn; bottom nav cũng chưa có `env(safe-area-inset-bottom)`.

Tác động mobile:

- Bottom tabs có thể bị home indicator che.
- Sheet `bottom-0` có thể sát mép dưới khó thao tác.
- `h-screen` có thể tạo double-scroll hoặc che nội dung khi browser chrome thay đổi.

Khuyến nghị:

- Cập nhật viewport: `width=device-width, initial-scale=1.0, viewport-fit=cover`.
- Với app shell dùng `h-dvh`/`min-h-dvh` hoặc fallback CSS custom var nếu cần hỗ trợ rộng.
- `MobileBottomTabs` thêm safe-area padding.
- Các bottom sheet dùng `pb-[max(1rem,env(safe-area-inset-bottom))]` như `RangeFilterDropdown` đã làm.
- Tránh `calc(100vh - ...)` cho mobile; dùng flex parent `min-h-0` trong shell.

Rủi ro desktop: thấp nếu chỉ áp dụng mobile/safe-area.

### P1 - Có nhiều nguồn định nghĩa mobile breakpoint

File tiêu biểu:

- `frontend/src/lib/hooks/useIsMobile.ts`
- `frontend/src/components/ui/ui/use-mobile.ts`
- `frontend/src/components/company/CandleVolumeChart.tsx`
- `frontend/src/pages/CompanyDetail.tsx`
- `frontend/src/components/company/HealthScoreCard.tsx`

Codebase đang có ít nhất hai hook mobile và một số logic trực tiếp bằng `window.innerWidth`:

- `useIsMobile()` dùng `(max-width: 767px)`.
- shadcn `use-mobile.ts` dùng `window.innerWidth < MOBILE_BREAKPOINT`.
- Một số chart logic dùng `window.innerWidth < 640`.
- `CompanyDetail` tính chart height bằng `window.innerWidth < 640` và `window.innerHeight`.

Tác động:

- UI có thể đổi trạng thái ở 640px nhưng navigation/table đổi ở 768px.
- Tablet portrait có thể rơi vào trạng thái nửa desktop nửa mobile.
- Dễ phát sinh hydration/resize edge case nếu sau này SSR/PWA hoặc prerender.

Khuyến nghị:

- Chuẩn hóa breakpoint constants: `MOBILE_MAX = 767`, `SMALL_PHONE_MAX = 639` nếu cần.
- Không gọi `window.innerWidth` trực tiếp trong render; đưa vào hook `useViewportSize()`.
- Document rõ mobile/tablet policy.

Rủi ro desktop: thấp.

### P1 - Accessibility mobile còn rời rạc

Quan sát:

- Nhiều button có `title` thay vì visible label/aria-label, ví dụ chart buttons, user menu, indicator legend.
- Một số button icon-only thiếu hoặc phụ thuộc vào `title`.
- `tabIndex={-1}` trên password visibility buttons làm người dùng keyboard không truy cập được.
- Nhiều row clickable là `div`/`tr` với hover/cursor nhưng không có role/tab focus/mobile action state.
- `MobileBottomTabs` chưa có `aria-current="page"`.

Tác động mobile:

- Screen reader/touch accessibility kém.
- iOS/Android không hiển thị `title` như desktop hover.
- Người dùng keyboard hoặc switch control gặp khó.

Khuyến nghị:

- Icon-only buttons cần `aria-label`.
- Active nav link dùng `aria-current="page"`.
- Password show/hide buttons không nên bị loại khỏi tab order trừ khi có lý do mạnh.
- Clickable table/list rows mobile nên là `button`/`Link` hoặc có role/focus handling.
- Tooltip hover nên có tap/focus tương đương.

Rủi ro desktop: thấp, chủ yếu cải thiện semantics.

### P1 - Bundle/performance mobile có điểm cần tối ưu

Kết quả `npm run build` ngày 2026-07-03:

- Build pass.
- CSS bundle: `143.77 kB` minified, `23.05 kB` gzip.
- `vendor-charts`: `582.41 kB` minified, `172.10 kB` gzip, vượt cảnh báo 500 kB.
- `index`: `324.82 kB` minified, `103.68 kB` gzip.
- `CompanyDetail`: `155.94 kB` minified, `42.51 kB` gzip.
- Vite cảnh báo một số chunk lớn.

Tác động mobile:

- Chart library nặng có thể làm cold load chậm trên mạng 4G/thiết bị yếu.
- `CompanyDetail` là trang quan trọng nhưng khá nặng vì chứa chart, indicators, financials, profile logic trong một file lớn.
- CSS 143 kB là chấp nhận được nhưng cần theo dõi khi thêm nhiều mobile branch.

Khuyến nghị:

- Lazy-load chart-heavy modules sâu hơn, đặc biệt drawing/indicator dialogs.
- Tách `CompanyDetail` theo tab: chart/fundamental/financials/profile/events.
- Đảm bảo BigSnapshot/Statistics không kéo chart libraries khi chỉ xem Market/Screener.
- Sau khi thêm mobile list/sheets, kiểm tra bundle không tăng đáng kể.

Rủi ro desktop: trung bình nếu tách code; cần build và smoke test.

### P1 - Form/auth mobile không cùng hệ design và có hover-only language selector

File:

- `frontend/src/pages/Login.tsx`
- `frontend/src/pages/Register.tsx`
- `frontend/src/pages/ForgotPassword.tsx`
- `frontend/src/pages/ChangePassword.tsx`

Các trang auth dùng layout card riêng, bo góc lớn hơn terminal app, và language selector hover-only. Chúng không có bottom nav nên tránh được một số vấn đề shell, nhưng vẫn có:

- `min-h-screen` thay vì `min-h-dvh`.
- language menu khó dùng trên mobile.
- card `p-6`, logo `h-16`, margin `mb-8` có thể tốn chiều cao ở màn thấp.
- Google login text hard-coded tiếng Anh.

Khuyến nghị:

- Dùng controlled dropdown cho language selector.
- Mobile auth dùng `min-h-dvh`, padding nhỏ hơn ở màn thấp.
- Đưa Google login label vào i18n.
- Đồng bộ border radius/terminal tone nếu muốn cảm giác sản phẩm nhất quán.

Rủi ro desktop: thấp.

### P2 - Touch target và mật độ hiển thị cần chuẩn riêng

Codebase dùng rất nhiều `h-6`, `h-7`, `h-8`, `text-[10px]`, `text-[11px]` trong các control tài chính. Desktop terminal UI hợp lý, nhưng mobile nên có chuẩn riêng:

- Control chính: tối thiểu 36-40px.
- Icon-only: tối thiểu 40x40px nếu là thao tác quan trọng.
- Secondary dense rows có thể 32px nhưng cần khoảng cách đủ.
- Text dữ liệu có thể 11-12px, nhưng label điều hướng/tab không nên dưới 11px.

Khuyến nghị:

- Tạo token utility mobile: `.mobile-touch`, `.mobile-sheet-action`, `.mobile-data-row`.
- Không áp global tăng font, chỉ tăng ở controls có tương tác.

Rủi ro desktop: thấp.

### P2 - Dữ liệu bảng cần mobile information hierarchy, không chỉ ẩn cột

Nhiều bảng đang xử lý mobile bằng cách ẩn cột từ `sm/md/lg`. Đây là cần thiết nhưng chưa đủ. Với dữ liệu tài chính, mobile nên có hierarchy:

- Primary: ticker/index/sector + metric chính.
- Secondary: change/volume/market cap.
- Tertiary: valuation/range/foreign flow, mở bằng expand/detail.

Khuyến nghị:

- Định nghĩa `mobileSummaryFields` riêng cho từng bảng.
- Với table dài, dùng expandable row/card.
- Giữ table desktop nguyên vẹn.

Rủi ro desktop: thấp.

### P2 - Một số file/component cũ có thể gây nhiễu khi phát triển mobile

Các file như `frontend/src/components/layout/TopBar.tsx`, `frontend/src/components/screener/TopNavBar.tsx`, `StockTable.tsx.backup` vẫn tồn tại dù app shell hiện dùng `TerminalHeader`. Khi mở rộng mobile, dễ sửa nhầm component không còn dùng hoặc lấy pattern cũ.

Khuyến nghị:

- Xác nhận component nào còn được import.
- Ghi chú deprecated hoặc archive các file không dùng.
- Không lấy `TopBar` làm reference cho mobile hiện tại nếu không được render trong `App`.

Rủi ro desktop: thấp, nhưng cleanup nên làm riêng.

## Chiến lược triển khai không ảnh hưởng desktop

### Nguyên tắc

1. Không sửa class desktop hiện tại trừ khi có bug rõ.
2. Mọi thay đổi mobile nằm trong:
   - `md:hidden` / `hidden md:block`
   - `max-md:*`
   - `@media (max-width: 767px)`
   - `useIsMobile()` branch
3. Tách component mobile khi layout khác bản chất, ví dụ `StockMobileList`, `MobileFilterSheet`, `MobileMoreMenu`.
4. Không cố ép bảng desktop thành mobile bằng padding nhỏ hơn; với dữ liệu tài chính nên đổi mô hình hiển thị.
5. Giữ shared data/query logic, tách presentation.

### Breakpoint đề xuất

- Mobile: `< 768px`
- Tablet/compact desktop: `768px - 1023px`
- Desktop hiện tại: `>= 1024px`

Vì code đã dùng `useIsMobile()` tại `767px`, nên giữ nhất quán với `md`.

## Roadmap đề xuất

### Phase 1 - App shell và navigation

Mục tiêu: mobile có khung điều hướng dễ dùng.

- Rút `MobileBottomTabs` còn 4-5 item.
- Thêm More sheet cho Macro/Snapshot/Policy/About.
- Thêm safe-area padding.
- Chuyển mobile search trong `TerminalHeader` thành full-width search sheet.

Tác động desktop: gần như không.

### Phase 2 - Market/Screener mobile workflow

Mục tiêu: người dùng xem và lọc cổ phiếu trên mobile mà không phải kéo ngang liên tục.

- Tạo `StockMobileList`.
- Market dùng mobile list mặc định, column picker giữ cho advanced mode.
- Screener dùng `MobileFilterSheet` riêng.
- ICB filter dùng drill-down mobile.
- Context menu chuyển thành row overflow action.

Tác động desktop: thấp nếu giữ `StockTable` desktop branch.

### Phase 3 - Company mobile chart/detail

Mục tiêu: chart và thông tin mã dễ thao tác bằng một tay.

- Chart toolbar mobile gọn.
- Indicator/drawing tools vào sheet.
- Watchlist/index selector vào drawer.
- Company tabs cân nhắc thành segmented scroll hoặc dropdown.
- Sidebar info panels chuyển thành collapsible sections dưới chart.

Tác động desktop: thấp-trung bình.

### Phase 4 - Statistics mobile

Mục tiêu: các tab thống kê có layout đọc được và thao tác được.

- Tab selector mobile.
- Ranking tables thành list/cards.
- Tooltip hover thành tap detail.
- Panel phụ chuyển drawer/bottom sheet.

Tác động desktop: trung bình do nhiều tab.

### Phase 5 - Snapshot/Policy/Macro polish

Mục tiêu: hoàn thiện các màn hình phụ.

- Snapshot thêm compact summary cards.
- Policy detail padding mobile.
- Macro heatmap/legend mobile.
- Kiểm tra i18n dài tiếng Việt/Trung.

Tác động desktop: thấp.

## Danh sách kiểm thử mobile nên thêm

### Viewport

- iPhone SE: `375x667`
- iPhone 12/13/14: `390x844`
- Large phone: `430x932`
- Android common: `360x800`
- Tablet portrait: `768x1024`

### Luồng kiểm thử thủ công

1. Vào Market, đổi index, đổi exchange, mở column picker, mở một mã.
2. Vào Screener, mở filter, chọn P/E, vốn hóa, ngành ICB, clear filter.
3. Vào Company chart, đổi timeframe, đổi adjusted/unadjusted, bật indicator, chuyển tab financials/profile.
4. Vào Statistics, chuyển từng tab, đọc bảng ranking, dùng tooltip/tap detail.
5. Vào Snapshot, đọc Top10 và ICB sector.
6. Vào Policy, lọc category, mở detail, quay lại.
7. Vào Login/Register/Forgot Password trên điện thoại thật hoặc touch emulation, đổi ngôn ngữ, nhập form, mở/đóng OTP modal.
8. Kiểm tra iOS Safari/Chrome với home indicator: bottom tabs và bottom sheets không bị che.
9. Kiểm tra browser title/share preview không còn mojibake.

### Tiêu chí pass/fail

- Không có content bị che bởi bottom nav.
- Không có nút nhỏ hơn khoảng 36-40px ở workflow chính.
- Không có text quan trọng bị cắt mà không có cách xem đầy đủ.
- Không bắt buộc kéo ngang cho tác vụ phổ biến.
- Sheet/dropdown không vượt viewport.
- Desktop screenshot không đổi ở các trang đã chỉnh.
- Không có chức năng chính chỉ mở bằng hover.
- Không có chuỗi mojibake trong UI/metadata.
- Build production vẫn pass và không tăng chunk mobile-critical đáng kể.

## Quick wins

Các thay đổi nhỏ, lợi ích nhanh:

1. Giảm số tab trong `MobileBottomTabs` và thêm `More`.
2. Thêm `pb-[calc(56px+env(safe-area-inset-bottom))]` hoặc padding tương đương cho main mobile nếu nội dung bị bottom nav che.
3. Trong `MarketPage`, giảm padding mobile từ `px-8` xuống `px-2/px-3`.
4. Chuyển mobile search header thành icon mở sheet.
5. Thêm mobile drill-down cho ICB hoặc ít nhất giới hạn panel cascade bằng bottom sheet.
6. Ẩn footer phụ trong `StockTable` trên mobile hoặc rút gọn để không mất chiều cao.

## Kiến trúc component đề xuất

```text
TerminalLayout
  TerminalHeader
    DesktopNav
    MobileSearchTrigger -> MobileSearchSheet
  main
  DesktopStatusBar
  MobileBottomTabs
    Primary tabs
    MoreSheet

StockTable
  if mobile:
    StockMobileList
  else:
    StockDesktopVirtualTable

Screener
  DesktopFilterWorkbench
  MobileFilterSheet
  StockTable / StockMobileList

ICBFilterDropdown
  DesktopCascadingPanel
  MobileDrilldownSheet
```

## Kết luận

Có thể cải thiện mobile đáng kể mà không thay đổi giao diện PC. Hướng an toàn nhất là không "responsive hóa" toàn bộ desktop layout bằng cách thêm padding nhỏ hơn, mà tạo các nhánh mobile riêng cho những khu vực có workflow khác bản chất: bottom navigation, stock table, screener filter, chart tools và statistics tables.

Nếu chỉ làm một phần đầu tiên, nên bắt đầu từ `MobileBottomTabs` + `StockMobileList` + `MobileFilterSheet`, vì đây là các điểm ảnh hưởng trực tiếp nhất đến cảm giác "mobile còn kém và thiếu chức năng".
