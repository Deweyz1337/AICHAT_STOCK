"""Build a FiinTrade field-code translation bridge JSON.

Inputs:
- fiintrade/FIELD_MAPPING_VERIFIED.md: verified field_code -> Vietnamese label
- user_request/vnengine_translation_seed.json: VNEngine multilingual labels

Output:
- field-centric JSON that can safely update/augment VPS label tables.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path
from typing import Any


CODE_RE = re.compile(r"`([^`]+)`")
EMPHASIS_RE = re.compile(r"[*_`]+")
VERIFY_RE = re.compile(r"(✅|⚠️)")


MANUAL_LABEL_OVERRIDES = {
    "bsa1": "Tài sản ngắn hạn",
    "bsa2": "Tiền mặt, vàng bạc, đá quý / tiền và tương đương tiền",
    "bsa3": "Tiền mặt",
    "bsa4": "Các khoản tương đương tiền",
    "bsa5": "Đầu tư tài chính ngắn hạn",
    "bsa6": "Tài sản tài chính ghi nhận theo giá trị hợp lý thông qua lãi/lỗ / đầu tư ngắn hạn",
    "bsa7": "Dự phòng giảm giá chứng khoán kinh doanh",
    "bsa8": "Các khoản phải thu ngắn hạn",
    "bsa9": "Phải thu khách hàng",
    "bsa10": "Trả trước cho người bán",
    "bsa11": "Phải thu nội bộ ngắn hạn",
    "bsa12": "Phải thu về xây dựng cơ bản",
    "bsa13": "Phải thu ngắn hạn khác",
    "bsa14": "Dự phòng phải thu ngắn hạn khó đòi",
    "bsa16": "Hàng tồn kho theo giá gốc",
    "bsa17": "Dự phòng giảm giá hàng tồn kho",
    "bsa18": "Tài sản ngắn hạn khác",
    "bsa15": "Hàng tồn kho thuần",
    "bsa23": "Tài sản dài hạn",
    "bsa24": "Các khoản phải thu dài hạn",
    "bsa27": "Phải thu dài hạn khác",
    "bsa29": "Tài sản cố định",
    "bsa30": "Giá trị còn lại của tài sản cố định hữu hình",
    "bsa31": "Nguyên giá tài sản cố định hữu hình",
    "bsa32": "Hao mòn lũy kế tài sản cố định hữu hình",
    "bsa36": "Giá trị còn lại của tài sản cố định vô hình",
    "bsa37": "Nguyên giá tài sản cố định vô hình",
    "bsa38": "Hao mòn lũy kế tài sản cố định vô hình",
    "bsa40": "Bất động sản đầu tư",
    "bsa45": "Đầu tư vào công ty liên doanh, liên kết",
    "bsa46": "Đầu tư dài hạn khác",
    "bsa47": "Dự phòng giảm giá đầu tư dài hạn",
    "bsa49": "Tài sản dài hạn khác",
    "bsa50": "Chi phí trả trước dài hạn",
    "bsa51": "Tài sản thuế thu nhập hoãn lại",
    "bsa52": "Tài sản dài hạn khác chi tiết",
    "bsa53": "Tổng tài sản",
    "bsa54": "Tổng nợ phải trả",
    "bsa55": "Nợ ngắn hạn",
    "bsa58": "Người mua trả tiền trước ngắn hạn",
    "bsa59": "Thuế và các khoản phải nộp Nhà nước",
    "bsa60": "Phải trả người lao động",
    "bsa61": "Chi phí phải trả",
    "bsa56": "Vay và nợ thuê tài chính ngắn hạn",
    "bsa57": "Phải trả người bán ngắn hạn",
    "bsa64": "Phải trả dài hạn đến hạn trả",
    "bsa66": "Doanh thu chưa thực hiện ngắn hạn",
    "bsa67": "Nợ dài hạn",
    "bsa70": "Nợ dài hạn khác",
    "bsa72": "Phải trả dài hạn khác",
    "bsa76": "Quỹ khen thưởng, phúc lợi",
    "bsa78": "Vốn chủ sở hữu",
    "bsa80": "Vốn góp của chủ sở hữu / vốn của tổ chức tín dụng",
    "bsa81": "Vốn đầu tư của chủ sở hữu / thặng dư vốn cổ phần",
    "bsa82": "Thặng dư vốn cổ phần",
    "bsa88": "Quỹ dự trữ bắt buộc",
    "bsa89": "Quỹ khác thuộc vốn chủ sở hữu",
    "bsa96": "Tổng nợ phải trả và vốn chủ sở hữu",
    "bsa165": "Đầu tư nắm giữ đến ngày đáo hạn",
    "bsa178": "Lợi nhuận sau thuế chưa phân phối kỳ này",
    "bsa209": "Lợi thế thương mại",
    "bsa210": "Lợi ích cổ đông không kiểm soát",
    "bsa43": "Góp vốn, đầu tư dài hạn",
    "bsa79": "Vốn và quỹ",
    "bsa85": "Chênh lệch tỷ giá hối đoái",
    "bsa86": "Quỹ đầu tư phát triển",
    "bsa90": "Lợi nhuận chưa phân phối",
    "bsb97": "Tiền gửi tại Ngân hàng Nhà nước",
    "bsb98": "Tiền gửi tại các tổ chức tín dụng khác",
    "bsb99": "Chứng khoán kinh doanh ròng",
    "bsb100": "Chứng khoán kinh doanh gộp",
    "bsb101": "Dự phòng giảm giá chứng khoán kinh doanh",
    "bsb102": "Các công cụ tài chính phái sinh",
    "bsb103": "Cho vay khách hàng ròng",
    "bsb104": "Cho vay khách hàng gộp",
    "bsb105": "Dự phòng rủi ro cho vay khách hàng",
    "bsb106": "Chứng khoán đầu tư",
    "bsb107": "Chứng khoán đầu tư sẵn sàng để bán",
    "bsb108": "Chứng khoán đầu tư giữ đến ngày đáo hạn",
    "bsb109": "Dự phòng giảm giá chứng khoán đầu tư",
    "bsb110": "Tài sản Có khác",
    "bsb111": "Nợ Chính phủ và Ngân hàng Nhà nước",
    "bsb112": "Tiền gửi và vay các tổ chức tín dụng khác",
    "bsb113": "Tiền gửi của khách hàng",
    "bsb115": "Vốn tài trợ, ủy thác đầu tư",
    "bsb116": "Phát hành giấy tờ có giá",
    "bsb117": "Các khoản nợ khác",
    "bsb118": "Quỹ của tổ chức tín dụng",
    "cfa1": "Lợi nhuận trước thuế",
    "cfa2": "Khấu hao",
    "cfa3": "Các khoản dự phòng",
    "cfa4": "Lãi/lỗ chênh lệch tỷ giá chưa thực hiện",
    "cfa6": "Lãi/lỗ từ hoạt động đầu tư",
    "cfa7": "Chi phí lãi vay được cộng lại",
    "cfa8": "Điều chỉnh khác",
    "cfa9": "Lãi/lỗ trước thay đổi vốn lưu động",
    "cfa10": "Tăng/giảm các khoản phải thu / thay đổi vốn lưu động",
    "cfa11": "Tăng/giảm hàng tồn kho",
    "cfa12": "Tăng/giảm các khoản phải trả",
    "cfa13": "Tăng/giảm chi phí trả trước",
    "cfa14": "Tiền lãi thu được / tiền lãi vay đã trả",
    "cfa15": "Thuế thu nhập doanh nghiệp đã trả",
    "cfa16": "Tiền thu khác từ hoạt động kinh doanh",
    "cfa17": "Tiền chi khác cho hoạt động kinh doanh",
    "cfa18": "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
    "cfa19": "Thuế thu nhập doanh nghiệp đã nộp",
    "cfa20": "Tiền thu từ thanh lý tài sản cố định",
    "cfa21": "Tiền cho vay, mua công cụ nợ",
    "cfa22": "Tiền thu hồi cho vay",
    "cfa23": "Tiền chi mua tài sản cố định, tài sản dài hạn khác / chi đầu tư vào đơn vị khác",
    "cfa24": "Tiền thu từ thanh lý tài sản cố định / thu hồi đầu tư vào đơn vị khác",
    "cfa25": "Tiền thu lãi, cổ tức và lợi nhuận được chia",
    "cfa26": "Lưu chuyển tiền thuần từ hoạt động đầu tư",
    "cfa27": "Đầu tư vào doanh nghiệp khác / tiền thu từ phát hành cổ phiếu, nhận vốn góp",
    "cfa30": "Tiền chi trả nợ gốc vay",
    "cfa29": "Tiền vay ngắn hạn và dài hạn nhận được",
    "cfa31": "Thanh toán vốn gốc thuê tài chính",
    "cfa32": "Cổ tức, lợi nhuận đã trả cho chủ sở hữu",
    "cfa34": "Lưu chuyển tiền thuần từ hoạt động tài chính",
    "cfa35": "Lưu chuyển tiền thuần trong kỳ",
    "cfa37": "Ảnh hưởng của chênh lệch tỷ giá hối đoái",
    "cfa43": "Thuế thu nhập doanh nghiệp đã trả",
    "cfa105": "Tăng/giảm chứng khoán kinh doanh",
    "cfb48": "Tiền gửi tại Ngân hàng Nhà nước",
    "cfb49": "Tăng/giảm tiền gửi tại các tổ chức tín dụng khác",
    "cfb50": "Tăng/giảm chứng khoán kinh doanh",
    "cfb51": "Tăng/giảm các công cụ tài chính phái sinh",
    "cfb54": "Tăng/giảm nguồn dự phòng bù đắp tổn thất",
    "cfb55": "Tăng/giảm các khoản tiền gửi và cho vay các tổ chức tín dụng",
    "cfb56": "Tăng/giảm các khoản nợ Chính phủ và Ngân hàng Nhà nước",
    "cfb57": "Tăng/giảm tiền gửi và vay các tổ chức tín dụng khác",
    "cfb58": "Tăng/giảm tiền gửi của khách hàng",
    "cfb59": "Tăng/giảm vốn tài trợ, ủy thác đầu tư",
    "cfb60": "Tăng/giảm vốn tài trợ, ủy thác đầu tư của Chính phủ và các tổ chức tín dụng khác",
    "cfb61": "Tăng/giảm phát hành giấy tờ có giá",
    "cfb62": "Tăng/giảm lãi, phí phải trả",
    "cfb63": "Tăng/giảm lãi, phí phải thu",
    "cfb64": "Lưu chuyển tiền thuần từ hoạt động kinh doanh trước thuế thu nhập doanh nghiệp",
    "cfb67": "Chi từ các quỹ của tổ chức tín dụng",
    "cfb71": "Tiền thu nợ đã xử lý, xóa, bù đắp bằng nguồn rủi ro",
    "cfb72": "Thanh toán cho nhân viên và nhà cung cấp",
    "cfb75": "Thu nhập lãi và các khoản tương đương nhận được",
    "cfb76": "Chi phí lãi và các khoản tương đương đã trả",
    "cfb77": "Thu nhập thuần từ hoạt động kinh doanh ngoại hối và vàng",
    "cfb78": "Thu nhập từ hoạt động kinh doanh chứng khoán",
    "cfb79": "Thu nhập từ hoạt động dịch vụ nhận được",
    "cfb80": "Thu nhập khác",
    "cfb81": "Tăng/giảm khác về công nợ hoạt động",
    "cfb106": "Tiền thu các khoản nợ đã xử lý, bù đắp rủi ro",
    "cashCycle": "Chu kỳ chuyển đổi tiền mặt",
    "casa": "Tỷ lệ tiền gửi không kỳ hạn (CASA)",
    "isa1": "Doanh thu hoạt động / doanh thu bán hàng và cung cấp dịch vụ",
    "isa2": "Các khoản giảm trừ doanh thu",
    "isa3": "Doanh thu thuần về hoạt động kinh doanh",
    "isa4": "Chi phí hoạt động kinh doanh / giá vốn hàng bán",
    "isa5": "Lợi nhuận gộp",
    "isa6": "Thu nhập tài chính",
    "isa7": "Chi phí tài chính",
    "isa8": "Chi phí lãi vay",
    "isa9": "Chi phí bán hàng",
    "isa10": "Chi phí quản lý công ty chứng khoán / chi phí quản lý doanh nghiệp",
    "isa11": "Lợi nhuận từ hoạt động kinh doanh",
    "isa12": "Thu nhập khác",
    "isa13": "Chi phí khác",
    "isa14": "Thu nhập khác ròng",
    "isa15": "Lãi/lỗ từ công ty liên doanh, liên kết",
    "isa16": "Tổng lợi nhuận kế toán trước thuế",
    "isa17": "Chi phí thuế thu nhập hiện hành",
    "isa18": "Chi phí thuế thu nhập hoãn lại",
    "isa19": "Tổng chi phí thuế thu nhập doanh nghiệp",
    "isa20": "Lợi nhuận sau thuế",
    "isa21": "Lợi ích cổ đông không kiểm soát",
    "isa22": "Lợi nhuận sau thuế",
    "isa23": "Lãi cơ bản trên cổ phiếu",
    "isa24": "Lãi suy giảm trên cổ phiếu",
    "isa102": "Lợi nhuận từ công ty liên doanh, liên kết",
    "isb25": "Thu nhập lãi và các khoản thu nhập tương tự",
    "isb26": "Chi phí lãi và các chi phí tương tự",
    "isb28": "Thu nhập từ hoạt động dịch vụ",
    "isb29": "Chi phí hoạt động dịch vụ",
    "isb32": "Lãi/lỗ thuần từ mua bán chứng khoán kinh doanh",
    "isb33": "Lãi/lỗ thuần từ mua bán chứng khoán đầu tư",
    "isb34": "Thu nhập khác",
    "isb35": "Chi phí khác",
    "isb27": "Thu nhập lãi thuần",
    "isb30": "Lãi thuần từ hoạt động dịch vụ",
    "isb31": "Lãi/lỗ thuần từ hoạt động kinh doanh",
    "isb36": "Thu nhập khác ròng",
    "isb37": "Thu nhập từ góp vốn, mua cổ phần",
    "isb38": "Tổng thu nhập hoạt động",
    "isb39": "Chi phí quản lý doanh nghiệp",
    "isb40": "Lợi nhuận thuần từ hoạt động kinh doanh",
    "isb41": "Chi phí dự phòng rủi ro tín dụng",
    "nob65": "Huy động vốn",
    "nob66": "Dư nợ cho vay",
    "nob151": "Tỷ lệ an toàn vốn (CAR)",
    "rev": "Doanh thu / thu nhập lãi thuần",
    "ebit": "Lợi nhuận trước lãi vay và thuế (EBIT)",
    "ebitDa": "Lợi nhuận trước lãi vay, thuế, khấu hao và phân bổ (EBITDA)",
    "rqq72": "Lợi nhuận trước lãi vay và thuế (EBIT)",
    "rtq50": "Tăng trưởng tín dụng",
    "rtq51": "Tăng trưởng tiền gửi",
    "ryd21": "Hệ số giá trên lợi nhuận (P/E)",
    "ryd25": "Hệ số giá trên giá trị sổ sách (P/B)",
    "ryd26": "Hệ số giá trên doanh thu (P/S)",
    "ryd28": "Hệ số PEG",
    "ryd30": "Giá trị doanh nghiệp trên EBITDA (EV/EBITDA)",
    "ryq12": "Tỷ suất sinh lời trên vốn chủ sở hữu (ROE)",
    "ryq14": "Tỷ suất sinh lời trên tổng tài sản (ROA)",
    "ryq27": "Biên lợi nhuận trước lãi vay và thuế (biên EBIT)",
    "ryq31": "Vòng quay tổng tài sản",
    "ryq44": "Biên lãi ròng (NIM)",
    "ryq46": "Chi phí vốn (COF)",
    "ryq56": "Biên phí ròng",
    "ryq58": "Tỷ lệ nợ xấu (NPL)",
    "ryq71": "Đòn bẩy tài chính",
    "ryq76": "Tỷ suất sinh lời trên vốn đầu tư (ROIC)",
    "ryq77": "Khả năng thanh toán lãi vay",
    "operating": "Lợi nhuận từ hoạt động kinh doanh trước thay đổi vốn lưu động",
    "otherAssetBank": "Tài sản khác của ngân hàng",
    "otherAssetNonBank": "Tài sản khác",
    "otherLiabilties": "Nợ khác",
    "ryd3": "Cổ phiếu đang lưu hành",
    "ryd7": "Giá trị sổ sách trên mỗi cổ phiếu",
    "ryd11": "Vốn hóa thị trường",
    "ryd14": "Lãi cơ bản trên cổ phiếu",
    "ryq1": "Hệ số thanh toán tiền mặt",
    "ryq2": "Hệ số thanh toán nhanh",
    "ryq3": "Hệ số thanh toán hiện hành",
    "ryq6": "Vay ngắn hạn và dài hạn trên vốn chủ sở hữu",
    "ryq10": "Nợ trên vốn chủ sở hữu",
    "ryq16": "Số ngày thu tiền bình quân",
    "ryq18": "Số ngày tồn kho bình quân",
    "ryq20": "Số ngày thanh toán bình quân",
    "ryq25": "Biên lợi nhuận gộp",
    "ryq29": "Biên lợi nhuận ròng",
    "ryq34": "Tăng trưởng doanh thu cùng kỳ",
    "ryq39": "Tăng trưởng lợi nhuận cùng kỳ",
    "ryq45": "Tỷ suất sinh lời tài sản có sinh lãi",
    "ryq47": "Thu nhập ngoài lãi trên thu nhập từ lãi",
    "ryq48": "Tỷ lệ chi phí trên thu nhập",
    "ryq54": "Chỉ tiêu dự phòng chưa sử dụng",
    "ryq55": "Chỉ tiêu dự phòng chưa sử dụng",
    "ryq57": "Tỷ lệ cho vay trên huy động",
    "ryq59": "Tỷ lệ bao phủ nợ xấu",
    "ryq60": "Dự phòng rủi ro tín dụng trên dư nợ cho vay",
    "ryq61": "Chi phí dự phòng trên dư nợ cho vay",
    "ryq67": "Tăng trưởng thu nhập lãi thuần",
    "ryq91": "Vòng quay tài sản cố định",
    "rtq29": "Biên lợi nhuận ròng",
}


MANUAL_MULTILINGUAL_LABEL_OVERRIDES = {
    "bsa4": {
        "en": "Cash equivalents",
        "zh_cn": "现金等价物",
        "zh_tw": "現金等價物",
    },
    "bsa9": {
        "en": "Trade receivables",
        "zh_cn": "应收账款",
        "zh_tw": "應收帳款",
    },
    "bsa10": {
        "en": "Prepayments to suppliers",
        "zh_cn": "预付款项",
        "zh_tw": "預付款項",
    },
    "bsa17": {
        "en": "Allowance for decline in inventories",
        "zh_cn": "存货跌价准备",
        "zh_tw": "存貨跌價準備",
    },
    "bsa53": {
        "en": "Total assets",
        "zh_cn": "资产总计",
        "zh_tw": "資產總計",
    },
    "bsa54": {
        "en": "Total liabilities",
        "zh_cn": "负债合计",
        "zh_tw": "負債合計",
    },
    "bsa96": {
        "en": "Total liabilities and owners' equity",
        "zh_cn": "负债和所有者权益总计",
        "zh_tw": "負債及所有者權益總計",
    },
    "cfa3": {
        "en": "Provisions",
        "zh_cn": "各项准备",
        "zh_tw": "各項準備",
    },
    "cfa6": {
        "en": "Gain/loss from investing activities",
        "zh_cn": "投资活动损益",
        "zh_tw": "投資活動損益",
    },
    "cfa13": {
        "en": "Increase/decrease in prepaid expenses",
        "zh_cn": "预付费用增加/减少",
        "zh_tw": "預付費用增加/減少",
    },
    "cfa16": {
        "en": "Other cash receipts from operating activities",
        "zh_cn": "收到其他与经营活动有关的现金",
        "zh_tw": "收到其他與經營活動有關的現金",
    },
    "cfa17": {
        "en": "Other cash payments for operating activities",
        "zh_cn": "支付其他与经营活动有关的现金",
        "zh_tw": "支付其他與經營活動有關的現金",
    },
    "cfa105": {
        "en": "Increase/decrease in held-for-trading securities",
        "zh_cn": "交易性金融资产增加/减少",
        "zh_tw": "交易性金融資產增加/減少",
    },
    "cfa36": {
        "vi": "Tiền và tương đương tiền đầu kỳ",
        "en": "Cash and cash equivalents at beginning of period",
        "zh_cn": "期初现金及现金等价物余额",
        "zh_tw": "期初現金及現金等價物餘額",
    },
    "cfa38": {
        "vi": "Tiền và tương đương tiền cuối kỳ",
        "en": "Cash and cash equivalents at end of period",
        "zh_cn": "期末现金及现金等价物余额",
        "zh_tw": "期末現金及現金等價物餘額",
    },
    "cfb52": {
        "vi": "Tăng/giảm các khoản cho vay khách hàng",
        "en": "Increase/decrease in loans to customers",
        "zh_cn": "客户贷款增加/减少",
        "zh_tw": "客戶貸款增加/減少",
    },
    "cfb50": {
        "en": "Increase/decrease in held-for-trading securities",
        "zh_cn": "交易性金融资产增加/减少",
        "zh_tw": "交易性金融資產增加/減少",
    },
    "isa9": {
        "en": "Selling expenses",
        "zh_cn": "销售费用",
        "zh_tw": "銷售費用",
    },
    "ryq67": {
        "en": "Net interest income growth",
        "zh_cn": "净利息收入增长",
        "zh_tw": "淨利息收入成長",
    },
}


MANUAL_REVIEWED_OK_FIELDS = {
    "bsa43",
    "bsa85",
    "bsa90",
    "bsb116",
    "bsb117",
    "bsb121",
    "isb26",
    "isb28",
    "isb29",
    "isb34",
    "isb35",
    "isb39",
    "isb41",
    "nob65",
    "nob66",
    "ryq71",
}


MANUAL_CONTEXT_DEPENDENT_FIELDS = {
    "bsa2",
    "cfa23",
    "cfa24",
    "cfa27",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build FiinTrade verified translation bridge")
    parser.add_argument("--mapping-md", default="fiintrade/FIELD_MAPPING_VERIFIED.md")
    parser.add_argument("--translation-seed", default="user_request/vnengine_translation_seed.json")
    parser.add_argument("--vps-catalog", default="tmp_vnengine_compare/vps_fiintrade_field_catalog.csv")
    parser.add_argument("--out", default="user_request/fiintrade_verified_translation_bridge.json")
    parser.add_argument("--overrides-json", default="tools/manual_translation_overrides.json")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    overrides_path = Path(args.overrides_json)
    if overrides_path.exists():
        try:
            loaded_overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
            for code, data in loaded_overrides.items():
                langs = {k: v for k, v in data.items() if k in ("en", "zh_cn", "zh_tw") and v}
                if langs:
                    MANUAL_MULTILINGUAL_LABEL_OVERRIDES.setdefault(code, {}).update(langs)
            print(f"Loaded {len(loaded_overrides)} external multilingual overrides from {overrides_path}")
        except Exception as e:
            print(f"Warning: Failed to load external overrides: {e}")

    md_path = Path(args.mapping_md)
    seed_path = Path(args.translation_seed)
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    seed_index = build_seed_index(seed)
    mappings = parse_markdown(md_path)
    for item in mappings:
        apply_manual_translation_override(item)
    enriched = [enrich_mapping(item, seed_index) for item in mappings]
    for item in enriched:
        apply_manual_multilingual_override(item)
    for item in enriched:
        apply_manual_reviewed_ok(item)
    for item in enriched:
        apply_manual_context_flags(item)
    payload = {
        "source": {
            "verified_mapping": str(md_path),
            "translation_seed": str(seed_path),
        },
        "version": 1,
        "usage": {
            "safe_update_key": "field_code",
            "target_candidates": [
                "equity_core.fiintrade_field_catalog",
                "new reference_data.fiintrade_field_translations",
            ],
            "rule": "Only update field labels when importable=true, context_dependent=false, and verification_status is ui_verified or verified_registry.",
        },
        "summary": summarize(enriched),
        "fields": enriched,
    }
    vps_catalog_path = Path(args.vps_catalog)
    if vps_catalog_path.exists():
        payload["vps_catalog_alignment"] = align_vps_catalog(enriched, vps_catalog_path)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": "success", "out": str(out_path), **payload["summary"]}, ensure_ascii=False))
    return 0


def parse_markdown(path: Path) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    current_h2 = ""
    current_h3 = ""
    mappings: dict[str, dict[str, Any]] = {}
    for line_no, line in enumerate(lines, start=1):
        if line.startswith("## "):
            current_h2 = strip_markdown(line.lstrip("# "))
            current_h3 = ""
            continue
        if line.startswith("### "):
            current_h3 = strip_markdown(line.lstrip("# "))
            continue
        if not line.startswith("|") or "`" not in line:
            continue
        cells = split_md_row(line)
        if len(cells) < 2 or cells[0].lower() in {"code", "api code", "#", "---"}:
            continue
        code_match = CODE_RE.search(cells[0]) or CODE_RE.search(line)
        if not code_match:
            continue
        code = code_match.group(1).strip()
        if is_metadata_code(code):
            continue
        if is_metadata_row(cells, line):
            continue
        label_cell = pick_label_cell(cells)
        label_vi = clean_label(label_cell)
        if not code or not label_vi or is_value_like(label_vi):
            continue
        verification = infer_verification(line, current_h2, current_h3)
        item = mappings.setdefault(
            code,
            {
                "field_code": code,
                "labels": {"vi": label_vi},
                "statement_type": infer_statement_type(code, current_h2),
                "scope": infer_scope(code, current_h3, label_vi),
                "verification_status": verification,
                "source_sections": [],
                "notes": [],
            },
        )
        if label_score(label_vi, verification) > label_score(item["labels"].get("vi", ""), item.get("verification_status", "")):
            item["labels"]["vi"] = label_vi
            item["statement_type"] = infer_statement_type(code, current_h2)
            item["scope"] = infer_scope(code, current_h3, label_vi)
            item["verification_status"] = verification
        section = compact({"h2": current_h2, "h3": current_h3, "line": line_no})
        item["source_sections"].append(section)
        note = extract_note(label_cell)
        if note and note not in item["notes"]:
            item["notes"].append(note)
        if is_context_dependent_label(label_vi, label_cell, line):
            item["context_dependent"] = True
        apply_manual_quality_flags(item)
    return sorted(mappings.values(), key=lambda item: natural_key(item["field_code"]))


def split_md_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def pick_label_cell(cells: list[str]) -> str:
    if len(cells) >= 4 and cells[0].strip().isdigit():
        return cells[3]
    if len(cells) >= 3 and cells[0].lower() == "api code":
        return cells[2]
    if len(cells) >= 3 and is_value_like(cells[1]):
        return cells[2]
    return cells[1]


def is_metadata_row(cells: list[str], line: str) -> bool:
    text = strip_markdown(" ".join(cells)).lower()
    if "skipped fields" in text or "both stockratios" in text:
        return True
    return "→" in line or "->" in line


def is_metadata_code(code: str) -> bool:
    return "*" in code or code.startswith("Get")


def is_context_dependent_label(label_vi: str, label_cell: str, line: str) -> bool:
    text = f"{label_vi} {label_cell} {line}"
    return bool(
        "context-dependent" in text.lower()
        or "/" in label_vi
        or " / " in label_cell
        or re.search(r"\b(NH|CK|BH|CT)\s*[=:]", text)
        or re.search(r"\((CK|CT|BH|BH/CT|CK\+BH\+CT|BH only|BH key!)", text, re.IGNORECASE)
    )


def clean_label(value: str) -> str:
    text = strip_markdown(value)
    text = re.sub(r"^[⊕=+\-\s]+", "", text)
    text = re.sub(r"\s+\((all non-bank|BH key!|BH only|BH/CT only)\)\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_markdown(value: str) -> str:
    text = CODE_RE.sub(r"\1", value)
    text = EMPHASIS_RE.sub("", text)
    text = text.replace("⚠️", "").replace("✅", "")
    text = text.replace("<br>", " ").replace("<br/>", " ")
    return text.strip()


def extract_note(value: str) -> str | None:
    text = strip_markdown(value)
    if "⚠️" in value:
        return text
    if "NOT " in value or "duplicate" in text.lower() or "context" in text.lower():
        return text
    if re.search(r"\((all non-bank|BH key!|BH only|BH/CT only)\)", text, re.IGNORECASE):
        return text
    return None


def is_value_like(value: str) -> bool:
    text = value.strip()
    return bool(re.fullmatch(r"[-—0-9,.%BM ]+", text))


def label_score(label: str, verification: str) -> tuple[int, int, int]:
    text = label.lower()
    bad = int(any(marker in text for marker in ("both stockratios", "stockstatements eav", "skipped", "not mapped")))
    verification_rank = {"ui_verified": 3, "verified_registry": 2, "api_only_or_caution": 1}.get(verification, 0)
    return (-bad, verification_rank, len(label))


def infer_statement_type(code: str, h2: str) -> str:
    lowered = h2.lower()
    if "chỉ số" in lowered or code.startswith(("ry", "rt", "rd", "rq", "nob")) or code in {"rev", "casa", "cashCycle"}:
        return "ratio"
    if "cân đối" in lowered or code.startswith("bs"):
        return "balance_sheet"
    if "kết quả" in lowered or code.startswith(("is", "ebit")):
        return "income_statement"
    if "lưu chuyển" in lowered or code.startswith("cf") or code == "operating":
        return "cash_flow"
    return "unknown"


def infer_scope(code: str, h3: str, label: str) -> str:
    text = f"{h3} {label}".lower()
    ascii_text = norm(text)
    if "phi ngan hang" in ascii_text or "non bank" in ascii_text:
        return "non_bank"
    if "ngan hang" in ascii_text or "nh only" in text or code.startswith(("bsb", "isb", "cfb")):
        return "bank"
    if "chung khoan" in ascii_text or "ck-specific" in text or code.startswith(("bss", "iss", "cfs")):
        return "securities"
    if "bao hiem" in ascii_text or code.startswith(("bsi", "isi", "cfi")):
        return "insurance"
    return "universal"


def infer_verification(line: str, h2: str, h3: str) -> str:
    text = f"{line} {h2} {h3}"
    if "⚠️" in text:
        return "api_only_or_caution"
    if "✅" in text or "verified" in text.lower():
        return "ui_verified"
    return "verified_registry"


def build_seed_index(seed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for term in seed.get("financial_statement_terms", []):
        labels = term.get("labels", {})
        vi = labels.get("vi")
        if vi:
            index.setdefault(norm(vi), term)
    for term in seed.get("derived_metrics", []):
        labels = term.get("labels", {})
        vi = labels.get("vi")
        if vi:
            index.setdefault(norm(vi), term)
    return index


def enrich_mapping(item: dict[str, Any], seed_index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    label_vi = item.get("labels", {}).get("vi", "")
    match = seed_index.get(norm(label_vi))
    if match:
        labels = dict(item["labels"])
        for key, value in match.get("labels", {}).items():
            labels.setdefault(key, value)
        item["labels"] = labels
        item["vnengine_match"] = compact(
            {
                "match_type": "normalized_label",
                "report_norm_id": match.get("report_norm_id"),
                "business_type": match.get("business_type"),
                "report_type": match.get("report_type"),
                "term_id": match.get("term_id"),
                "metric_code": match.get("metric_code"),
            }
        )
    return item


def norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\b(ctcp|cong ty co phan|tong|subtotal|total)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def summarize(items: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "field_count": len(items),
        "importable_field_count": sum(1 for item in items if item.get("importable", True)),
        "ui_verified_or_registry": sum(1 for item in items if item.get("verification_status") in {"ui_verified", "verified_registry"}),
        "api_only_or_caution": sum(1 for item in items if item.get("verification_status") == "api_only_or_caution"),
        "duplicate_alias": sum(1 for item in items if item.get("verification_status") == "duplicate_alias"),
        "context_dependent": sum(1 for item in items if item.get("context_dependent")),
        "vnengine_matched": sum(1 for item in items if item.get("vnengine_match")),
    }


def align_vps_catalog(items: list[dict[str, Any]], catalog_path: Path) -> dict[str, Any]:
    by_code = {item["field_code"]: item for item in items}
    by_lower = {item["field_code"].lower(): item for item in items}
    with catalog_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    covered = []
    covered_case_variant = []
    update_candidates = []
    unlabeled_not_covered = []
    for row in rows:
        code = row.get("field_code", "")
        label = (row.get("display_name_vi") or row.get("label") or "").strip()
        item = by_code.get(code)
        if not item:
            item = by_lower.get(code.lower())
            if item:
                covered_case_variant.append({"vps_field_code": code, "bridge_field_code": item["field_code"]})
        if item:
            covered.append(code)
            if (
                not label
                and item.get("verification_status") in {"ui_verified", "verified_registry"}
                and item.get("importable", True)
                and not item.get("context_dependent")
            ):
                update_candidates.append(
                    {
                        "field_code": code,
                        "bridge_field_code": item["field_code"],
                        "display_name_vi": item.get("labels", {}).get("vi"),
                        "verification_status": item.get("verification_status"),
                        "context_dependent": bool(item.get("context_dependent")),
                    }
                )
        elif not label:
            unlabeled_not_covered.append(code)

    catalog_codes_lower = {row.get("field_code", "").lower() for row in rows}
    bridge_not_in_catalog = [item["field_code"] for item in items if item["field_code"].lower() not in catalog_codes_lower]
    return {
        "source_csv": str(catalog_path),
        "vps_catalog_rows": len(rows),
        "bridge_fields": len(items),
        "covered": len(covered),
        "covered_case_variant": covered_case_variant,
        "safe_update_candidates": update_candidates,
        "safe_update_candidate_count": len(update_candidates),
        "bridge_not_in_catalog_count": len(bridge_not_in_catalog),
        "bridge_not_in_catalog_sample": bridge_not_in_catalog[:50],
        "unlabeled_not_covered_count": len(unlabeled_not_covered),
        "unlabeled_not_covered_sample": unlabeled_not_covered[:50],
    }


def apply_manual_quality_flags(item: dict[str, Any]) -> None:
    label = item.get("labels", {}).get("vi", "")
    duplicate_match = re.search(r"(?:=\s*)?([A-Za-z0-9_]+)\s+\(duplicate\)", label, re.IGNORECASE)
    if duplicate_match:
        item["alias_of"] = duplicate_match.group(1)
        item["verification_status"] = "duplicate_alias"
        item["importable"] = False
        item["labels"]["vi"] = f"Alias của {duplicate_match.group(1)}"
        return
    if "..." in label:
        item["importable"] = False
        item.setdefault("quality_flags", []).append("truncated_label")


def apply_manual_translation_override(item: dict[str, Any]) -> None:
    corrected = MANUAL_LABEL_OVERRIDES.get(item["field_code"])
    if not corrected:
        return
    original = item["labels"].get("vi")
    if original == corrected:
        return
    item["labels"]["vi"] = corrected
    if item.get("quality_flags") == ["truncated_label"]:
        item.pop("quality_flags", None)
        item["importable"] = True
    item.setdefault("translation_audit", []).append(
        {
            "type": "manual_financial_translation_correction",
            "original_vi": original,
            "corrected_vi": corrected,
            "reason": "Chuẩn hóa nhãn viết tắt sang thuật ngữ báo cáo tài chính tiếng Việt đầy đủ.",
        }
    )


def apply_manual_multilingual_override(item: dict[str, Any]) -> None:
    corrected = MANUAL_MULTILINGUAL_LABEL_OVERRIDES.get(item["field_code"])
    if not corrected:
        return
    labels = item.setdefault("labels", {})
    changed: dict[str, dict[str, str | None]] = {}
    for key, value in corrected.items():
        original = labels.get(key)
        if original != value:
            labels[key] = value
            changed[key] = {"original": original, "corrected": value}
    if changed:
        item.setdefault("translation_audit", []).append(
            {
                "type": "manual_multilingual_financial_translation_correction",
                "changes": changed,
                "reason": "Chuẩn hóa thuật ngữ tài chính đa ngôn ngữ, bao gồm tiếng Trung giản thể và phồn thể.",
            }
        )


def apply_manual_reviewed_ok(item: dict[str, Any]) -> None:
    if item["field_code"] not in MANUAL_REVIEWED_OK_FIELDS or item.get("translation_audit"):
        return
    item.setdefault("translation_audit", []).append(
        {
            "type": "manual_financial_translation_reviewed_no_change",
            "reason": "Nhãn đã đúng thuật ngữ tài chính chuyên ngành; không cần chỉnh sửa.",
        }
    )


def apply_manual_context_flags(item: dict[str, Any]) -> None:
    if item["field_code"] in MANUAL_CONTEXT_DEPENDENT_FIELDS:
        item["context_dependent"] = True


def natural_key(value: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", value)]


def compact(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if item not in (None, "", [], {})}


if __name__ == "__main__":
    raise SystemExit(main())
