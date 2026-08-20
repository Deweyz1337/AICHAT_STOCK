'''
DO NOT EDIT MANUALLY - Auto-generated from docs/health_scoring/scoring_profiles.json
'''

SCORING_PROFILES = {
    "_pillar_definitions": {
        "profitability": "Khả năng sinh lời - Đo lường hiệu quả tạo ra lợi nhuận từ doanh thu và tài sản (ROE, ROA, Biên LN)",
        "growth": "Tăng trưởng - Tốc độ mở rộng quy mô kinh doanh qua thời gian (Doanh thu, Lợi nhuận, Vốn)",
        "leverage": "An toàn tài chính - Mức độ sử dụng nợ và khả năng đáp ứng nghĩa vụ tài chính (Nợ/Vốn, Thanh toán lãi vay)",
        "efficiency": "Hiệu quả hoạt động - Khả năng sử dụng tài sản và quản lý vốn lưu động (Vòng quay, Dòng tiền, Thời gian thu hồi)",
        "valuation": "Định giá thị trường - Mức giá thị trường so với giá trị nội tại (P/E, P/B, Cổ tức, EV/EBITDA)"
    },
    "_weight_rationale": {
        "note": "Tổng weight của 5 pillars = 100%. Trọng số được thiết kế dựa trên đặc thù ngành theo nghiên cứu thị trường",
        "banking": "Ngân hàng ưu tiên NIM, Asset Quality (CAMELS framework) - Leverage cao vì an toàn vốn quan trọng",
        "capital_intensive": "BĐS, Dầu khí, Tiện ích - Cashflow và Leverage quan trọng do đòn bẩy tài chính cao",
        "consumer_facing": "Bán lẻ, F&B, Hàng tiêu dùng - Efficiency cao (Inventory Turnover là key metric)",
        "high_growth": "Công nghệ, Y tế, Truyền thông - Growth cao nhất vì đây là value driver chính"
    },
    "ngan_hang": {
        "description": "Ngân hàng - Framework CAMELS: Capital Adequacy, Asset Quality, Management, Earnings, Liquidity, Sensitivity",
        "form": "ngan_hang",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Earnings - NIM là thước đo chính của ngân hàng",
                "metrics": [
                    "Tỷ lệ thu nhập lãi thuần (NIM)",
                    "ROE bình quân 4 quý gần nhất",
                    "ROA bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Tăng trưởng tín dụng và huy động - Ngân hàng ưu tiên ổn định hơn tăng trưởng nhanh",
                "metrics": [
                    "Tăng trưởng lợi nhuận sau thuế của CĐ ngân hàng mẹ",
                    "Tăng trưởng dư nợ cho vay",
                    "Tăng trưởng huy động vốn khách hàng",
                    "Tăng trưởng thu nhập lãi thuần"
                ]
            },
            "leverage": {
                "weight": 30,
                "description": "Capital Adequacy + Asset Quality - Quan trọng nhất trong ngân hàng (Basel III, CAMELS)",
                "metrics": [
                    "Vốn chủ sở hữu/Tổng tài sản Có",
                    "Vốn chủ sở hữu/Tổng vốn huy động",
                    "Dự phòng rủi ro tín dụng/Tổng dư nợ",
                    "Dư nợ cho vay khách hàng/Tổng vốn huy động (LDR)"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Cost-to-Income Ratio và hiệu quả sử dụng tài sản sinh lãi",
                "metrics": [
                    "Tỷ lệ chi phí hoạt động/Tổng thu nhập HĐKD trước dự phòng (CIR)",
                    "Tài sản Có sinh lãi/Tổng tài sản Có",
                    "Tỷ suất sinh lợi của Tài sản Có sinh lãi (YOEA)",
                    "Tỷ lệ chi phí hình thành Tài sản Có sinh lãi (COF)"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/B là metric quan trọng nhất cho ngân hàng",
                "metrics": [
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "dich_vu_tai_chinh": {
        "description": "Dịch vụ tài chính (Chứng khoán, Quản lý quỹ) - Ưu tiên ROE, Fee Income, AUM Growth",
        "form": "dich_vu_tai_chinh",
        "pillars": {
            "profitability": {
                "weight": 30,
                "description": "ROE cao là đặc trưng của ngành chứng khoán",
                "metrics": [
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất lợi nhuận trên vốn chủ sở hữu bình quân (ROEA)",
                    "ROA bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 25,
                "description": "Tăng trưởng phí dịch vụ và tài sản quản lý",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu",
                    "Tăng trưởng tổng tài sản"
                ]
            },
            "leverage": {
                "weight": 20,
                "description": "Margin lending tạo rủi ro - cần kiểm soát đòn bẩy",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản",
                    "Tỷ số Nợ vay trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 15,
                "description": "Hiệu quả sử dụng vốn và thu hồi công nợ",
                "metrics": [
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Vòng quay vốn chủ sở hữu",
                    "Vòng quay phải thu khách hàng",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/B và P/E quan trọng cho định giá",
                "metrics": [
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "bao_hiem": {
        "description": "Bảo hiểm - Ưu tiên Combined Ratio (Loss + Expense), Solvency, Premium Growth",
        "form": "bao_hiem",
        "pillars": {
            "profitability": {
                "weight": 30,
                "description": "Biên lợi nhuận phản ánh Loss Ratio và quản lý rủi ro",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "ROA bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần"
                ]
            },
            "growth": {
                "weight": 20,
                "description": "Tăng trưởng phí bảo hiểm (Gross Written Premium)",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu",
                    "Tăng trưởng tổng tài sản"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Solvency Ratio - Khả năng chi trả bồi thường là yếu tố sống còn",
                "metrics": [
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số thanh toán nhanh",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 15,
                "description": "Expense Ratio và hiệu quả đầu tư dự phòng",
                "metrics": [
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Tỷ số thanh toán bằng tiền mặt",
                    "Vòng quay vốn chủ sở hữu"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/B phổ biến cho định giá bảo hiểm",
                "metrics": [
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "bat_dong_san": {
        "description": "Bất động sản - Ưu tiên Debt Coverage Ratio, Cash Flow, Inventory (Dự án dở dang)",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 20,
                "description": "Gross Margin cao do đặc thù ngành",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Tăng trưởng chậm và theo chu kỳ",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng tổng tài sản",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 30,
                "description": "Debt Coverage Ratio quan trọng nhất - BĐS thường có đòn bẩy cao",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ vay trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Cash Flow và Inventory Turnover (dự án) là key metrics",
                "metrics": [
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD",
                    "Hàng tồn kho/Tài sản ngắn hạn",
                    "Tỷ số dòng tiền HĐKD trên doanh thu thuần"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/B và NAV là chuẩn định giá BĐS",
                "metrics": [
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "xay_dung_vat_lieu": {
        "description": "Xây dựng và Vật liệu - Ưu tiên Accounts Receivable Turnover, Cash Flow dự án, Gross Margin",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 20,
                "description": "Gross Margin thấp do cạnh tranh cao",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 15,
                "description": "Tăng trưởng theo chu kỳ đầu tư công",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 20,
                "description": "Current Ratio quan trọng do vốn lưu động lớn",
                "metrics": [
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số thanh toán nhanh"
                ]
            },
            "efficiency": {
                "weight": 35,
                "description": "A/R Turnover và Collection Period là key metrics của ngành xây dựng",
                "metrics": [
                    "Vòng quay phải thu khách hàng",
                    "Thời gian thu tiền khách hàng bình quân",
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E thấp là phổ biến cho ngành",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "hang_dich_vu_cong_nghiep": {
        "description": "Hàng & Dịch vụ Công nghiệp - Ưu tiên Asset Turnover, EBITDA Margin, Operating Efficiency",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "EBITDA Margin là thước đo chính",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "Tỷ lệ lãi EBITDA",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần"
                ]
            },
            "growth": {
                "weight": 20,
                "description": "Tăng trưởng ổn định theo sản xuất công nghiệp",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 20,
                "description": "D/E Ratio phù hợp ngành",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số Nợ trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Asset Turnover và Fixed Asset Utilization",
                "metrics": [
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
                    "Vòng quay hàng tồn kho",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "EV/EBITDA phổ biến cho ngành công nghiệp",
                "metrics": [
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "thuc_pham_do_uong": {
        "description": "Thực phẩm và đồ uống - Ưu tiên Inventory Turnover, Gross Margin, Brand Premium",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin cao cho sản phẩm có thương hiệu",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 20,
                "description": "Tăng trưởng ổn định theo tiêu dùng",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 15,
                "description": "Đòn bẩy thấp hơn ngành công nghiệp nặng",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số thanh toán nhanh",
                    "Khả năng thanh toán lãi vay"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Inventory Turnover cực kỳ quan trọng (hàng có hạn sử dụng)",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Thời gian tồn kho bình quân",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E premium cho thương hiệu mạnh",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "dien_nuoc_xang_dau": {
        "description": "Điện, nước & xăng dầu - Ưu tiên Debt Service Coverage, Stable Cash Flow, Dividend Yield",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "ROA và ROE ổn định là mục tiêu",
                "metrics": [
                    "ROE bình quân 4 quý gần nhất",
                    "ROA bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Tăng trưởng thấp, ổn định - Utility là defensive sector",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Debt Service Coverage Ratio là key metric (110-125%+ theo chuẩn)",
                "metrics": [
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Cash Flow ổn định là đặc trưng của Utility",
                "metrics": [
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD",
                    "Tỷ số dòng tiền HĐKD trên doanh thu thuần",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 15,
                "description": "Dividend Yield cao là đặc trưng - thu hút income investors",
                "metrics": [
                    "Tỷ suất cổ tức",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)"
                ]
            }
        }
    },
    "tai_nguyen_co_ban": {
        "description": "Tài nguyên Cơ bản (Khoáng sản, Kim loại) - Capital intensive, Commodity cycle exposure",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "EBITDA Margin phản ánh hiệu quả khai thác",
                "metrics": [
                    "Tỷ lệ lãi EBITDA",
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Tăng trưởng phụ thuộc giá commodity",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Capital intensive - cần quản lý nợ chặt",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Cash Flow và Fixed Asset Turnover quan trọng",
                "metrics": [
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD",
                    "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "EV/EBITDA phổ biến cho commodity companies",
                "metrics": [
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "hang_ca_nhan_gia_dung": {
        "description": "Hàng cá nhân & Gia dụng - Ưu tiên Inventory Turnover, Brand Margin, Consumer Growth",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin cao cho sản phẩm branded",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 25,
                "description": "Tăng trưởng theo thị trường tiêu dùng",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 15,
                "description": "Đòn bẩy thấp cho ngành tiêu dùng",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số thanh toán nhanh"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Inventory và A/R Turnover quan trọng",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Vòng quay phải thu khách hàng",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E và P/S cho consumer brands",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "hoa_chat": {
        "description": "Hóa chất - Ưu tiên COGS Management, Inventory Turnover, EBITDA Margin",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 30,
                "description": "Gross Margin và COGS/Revenue là key metrics",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "Giá vốn hàng bán/Doanh thu thuần",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần"
                ]
            },
            "growth": {
                "weight": 15,
                "description": "Tăng trưởng theo chu kỳ kinh tế",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 20,
                "description": "Capital intensive - quản lý nợ quan trọng",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Inventory Turnover và Production Efficiency",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Thời gian tồn kho bình quân",
                    "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "EV/EBITDA cho định giá",
                "metrics": [
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "y_te": {
        "description": "Y tế - Ưu tiên Revenue Growth, Gross Margin cao, R&D Investment",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin cao (50%+) là đặc trưng healthcare",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 35,
                "description": "Growth là value driver chính cho healthcare",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 15,
                "description": "Đòn bẩy thấp, ưu tiên balance sheet mạnh",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)"
                ]
            },
            "efficiency": {
                "weight": 15,
                "description": "Inventory và Cash Flow management",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E cao cho growth stocks",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)"
                ]
            }
        }
    },
    "du_lich_giai_tri": {
        "description": "Du lịch và Giải trí - Ưu tiên Revenue Recovery, Liquidity, Seasonality Management",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Margin biến động theo mùa",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 30,
                "description": "Revenue Growth quan trọng, đặc biệt post-COVID recovery",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Liquidity quan trọng do tính mùa vụ",
                "metrics": [
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số thanh toán nhanh",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Khả năng thanh toán lãi vay"
                ]
            },
            "efficiency": {
                "weight": 10,
                "description": "Cash management quan trọng",
                "metrics": [
                    "Tiền/Tài sản ngắn hạn",
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/S phổ biến khi earnings volatile",
                "metrics": [
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "truyen_thong": {
        "description": "Truyền thông - Ưu tiên Content Investment, Digital Revenue Growth, Margin Expansion",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Net Margin quan trọng khi content cost cao",
                "metrics": [
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 35,
                "description": "Digital transformation driving growth",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 15,
                "description": "Content investment có thể tạo debt",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)"
                ]
            },
            "efficiency": {
                "weight": 15,
                "description": "A/R collection và asset utilization",
                "metrics": [
                    "Vòng quay phải thu khách hàng",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/S và EV/EBITDA cho media",
                "metrics": [
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "cong_nghe_thong_tin": {
        "description": "Công nghệ Thông tin - Ưu tiên Revenue Growth, High Gross Margin, Asset-light Model",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin 60%+ là benchmark cho tech",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 40,
                "description": "Growth là value driver số 1 cho tech",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 10,
                "description": "Asset-light, ít cần vay nợ",
                "metrics": [
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tiền/Tài sản ngắn hạn",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 15,
                "description": "Cash conversion và AR collection",
                "metrics": [
                    "Vòng quay phải thu khách hàng",
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/S cho growth stocks, EV/EBITDA cho profitable",
                "metrics": [
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Chỉ số giá thị trường trên thu nhập (P/E)"
                ]
            }
        }
    },
    "ban_le": {
        "description": "Bán lẻ - Ưu tiên Inventory Turnover, Same-Store-Sales Growth, Gross Margin",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin và Net Margin (>5% là healthy)",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "ROE bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 20,
                "description": "Same-store-sales và store expansion",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 15,
                "description": "Current Ratio quan trọng cho working capital",
                "metrics": [
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tiền/Tài sản ngắn hạn"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Inventory Turnover là KEY metric của retail",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Thời gian tồn kho bình quân",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)",
                    "Vòng quay phải thu khách hàng"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E và P/S cho retail",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Chỉ số giá thị trường trên doanh thu thuần (P/S)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "dau_khi": {
        "description": "Dầu khí - Ưu tiên EBITDA, Cash Flow, Reserve Replacement, EV/BOE",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "EBITDA Margin do D&A cao",
                "metrics": [
                    "Tỷ lệ lãi EBITDA",
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Phụ thuộc giá dầu, reserve thay thế",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Debt/EBITDA quan trọng cho oil & gas",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Cash Flow from Operations là lifeline",
                "metrics": [
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD",
                    "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "EV/EBITDA và EV/BOE cho oil & gas",
                "metrics": [
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Tỷ suất cổ tức",
                    "Chỉ số giá thị trường trên giá trị sổ sách (P/B)"
                ]
            }
        }
    },
    "o_to_phu_tung": {
        "description": "Ô tô và phụ tùng - Ưu tiên Inventory Turnover, Production Efficiency, Cash Conversion Cycle",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "Gross Margin thấp, volume-driven",
                "metrics": [
                    "Tỷ suất lợi nhuận gộp biên",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 15,
                "description": "Tăng trưởng theo chu kỳ kinh tế",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng  lợi nhuận gộp"
                ]
            },
            "leverage": {
                "weight": 20,
                "description": "Capital intensive, cần vốn đầu tư lớn",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số thanh toán hiện hành (ngắn hạn)",
                    "Tỷ số Nợ trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 30,
                "description": "Inventory và Cash Conversion Cycle là key",
                "metrics": [
                    "Vòng quay hàng tồn kho",
                    "Thời gian tồn kho bình quân",
                    "Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)",
                    "Dòng tiền từ HĐKD trên Tổng tài sản"
                ]
            },
            "valuation": {
                "weight": 10,
                "description": "P/E và EV/EBITDA cho automotive",
                "metrics": [
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)",
                    "Tỷ suất cổ tức"
                ]
            }
        }
    },
    "vien_thong": {
        "description": "Viễn thông - Ưu tiên ARPU, Stable Cash Flow, CapEx Efficiency, Dividend Yield",
        "form": "cong_ty_co_phan",
        "pillars": {
            "profitability": {
                "weight": 25,
                "description": "EBITDA Margin và Operating Margin quan trọng",
                "metrics": [
                    "Tỷ lệ lãi EBITDA",
                    "ROE bình quân 4 quý gần nhất",
                    "Tỷ suất sinh lợi trên doanh thu thuần",
                    "Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)"
                ]
            },
            "growth": {
                "weight": 10,
                "description": "Mature industry, growth chậm",
                "metrics": [
                    "Tăng trưởng  doanh thu thuần",
                    "Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ",
                    "Tăng trưởng vốn chủ sở hữu"
                ]
            },
            "leverage": {
                "weight": 25,
                "description": "Net Debt/EBITDA quan trọng cho telecom (CapEx cao)",
                "metrics": [
                    "Tỷ số Nợ trên Vốn chủ sở hữu",
                    "Khả năng thanh toán lãi vay",
                    "Tỷ số Nợ trên Tổng tài sản",
                    "Tỷ số Vốn chủ sở hữu trên Tổng tài sản"
                ]
            },
            "efficiency": {
                "weight": 25,
                "description": "Cash Flow và CapEx Efficiency quan trọng",
                "metrics": [
                    "Dòng tiền từ HĐKD trên Tổng tài sản",
                    "Khả năng thanh toán nợ từ dòng tiền HĐKD",
                    "Tỷ số dòng tiền HĐKD trên doanh thu thuần",
                    "Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)"
                ]
            },
            "valuation": {
                "weight": 15,
                "description": "Dividend Yield cao là đặc trưng telecom",
                "metrics": [
                    "Tỷ suất cổ tức",
                    "Chỉ số giá thị trường trên thu nhập (P/E)",
                    "Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)"
                ]
            }
        }
    }
}
