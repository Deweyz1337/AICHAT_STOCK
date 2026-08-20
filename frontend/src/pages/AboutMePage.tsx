import { ShieldCheck, Phone, MessageCircle, Database, BarChart3, Building2, BriefcaseBusiness } from "lucide-react";
import { useLanguageStore, type Language } from "../lib/store/languageStore";

type AboutCopy = {
    title: string;
    badge: string;
    subtitle: string;
    greeting: string;
    intro: string;
    bioTitle: string;
    credentials: string[];
    sharingTitle: string;
    sharingDesc: string;
    offers: Array<{ term: string; desc: string; icon: typeof Database; fullWidth?: boolean }>;
    contactTitle: string;
    contactText: string;
    phoneLabel: string;
    wechatLabel: string;
    qrDesc: string;
};

const aboutCopy: Record<"cn" | "tw", AboutCopy> = {
    cn: {
        title: "关于我",
        badge: "越南证券从业者",
        subtitle: "潘青玉的个人简介与服务范畴。一位致力于整理越南结构化市场数据并协助证券业务办理的行业从业人员。",
        greeting: "你好，我是潘青玉。",
        intro: "我是一个土生土长的越南人，工作并定居在胡志明市。毕业于胡志明国家大学经济与法律大学。从业越南证券市场行业。因为工作和兴趣的需要，我日常能够熟练地使用中文与英文工作，无障碍地与中文投资者交流越南资本市场的最新动态。",
        bioTitle: "专业资质",
        credentials: [
            "越南证券经纪从业资格证 (SSC 颁发)",
            "越南基金管理从业资格证 (SSC 颁发)",
            "美国金融分析师一等级 (CFA Level I) —— 以全球前 10% 的高分通过",
        ],
        sharingTitle: "数据共享与日常服务",
        sharingDesc: "由于工作的便利，我日常会接触并整理许多越南市场的结构化数据。如果你的投资研究有数据需要，我非常乐意跟你交换部分数据或帮你寻找越南资料资源：",
        offers: [
            { term: "宏观经济数据", desc: "越南宏观经济口径指标、进出口和 CPI 通胀数据，不等。", icon: BarChart3 },
            { term: "市场行情数据", desc: "越南上市个股的分钟级别、日级别交易数据不等。", icon: Database },
            { term: "上市公司财报", desc: "企业财务报表（资产与负债，利润表，现金流表），企业特殊指标与行业指标。", icon: Building2 },
            { term: "特殊与行业指标", desc: "三级行业分类的宽度分析、估值水位与核心财务比率。", icon: BarChart3 },
            { term: "本地证券业务", desc: "如果你需要办理越南本地证券相关业务，我也乐意提供在地协助。", icon: BriefcaseBusiness, fullWidth: true },
        ],
        contactTitle: "取得联系",
        contactText: "如果你对越南资本市场有研究兴趣，或者需要业务协助，欢迎随时联系我。我更希望将本站作为一个分享内容，与关注越南证券市场讨论、共同交流学习的窗口。",
        phoneLabel: "联系电话",
        wechatLabel: "微信联系（复制微信号）",
        qrDesc: "扫二维码，添加我为朋友",
    },
    tw: {
        title: "關於我",
        badge: "越南證券從業者",
        subtitle: "潘青玉的個人簡介與服務範疇。一位致力於整理越南結構化市場數據並協助證券業務辦理的行業從業人員。",
        greeting: "你好，我是潘青玉。",
        intro: "我是一個土生土長的越南人，工作並定居在胡志明市。畢業於胡志明國家大學經濟與法律大學。從業越南證券市場行業。因為工作和興趣的需要，我日常能夠熟練地使用中文與英文工作，無障礙地與中文投資者交流越南資本市場的最新動態。",
        bioTitle: "專業資質",
        credentials: [
            "越南證券經紀從業資格證 (SSC 頒發)",
            "越南基金管理從業資格證 (SSC 頒發)",
            "美國金融分析師一等級 (CFA Level I) —— 以全球前 10% 的高分通過",
        ],
        sharingTitle: "數據共享與日常服務",
        sharingDesc: "由於工作的便利，我日常會接觸並整理許多越南市場的結構化數據。如果您的投資研究有數據需要，我非常樂意跟您交換部分數據或幫您尋找越南資料資源：",
        offers: [
            { term: "宏觀經濟數據", desc: "越南宏觀經濟口徑指標、進出口和 CPI 通膨數據，不等。", icon: BarChart3 },
            { term: "市場行情數據", desc: "越南上市個股的分鐘級別、日級別交易數據不等。", icon: Database },
            { term: "上市公司財報", desc: "企業財務報表（資產與負債，利潤表，現金流表），企業特殊指標與行業指標。", icon: Building2 },
            { term: "特殊與行業指標", desc: "三級行業分類的寬度分析、估值水位與核心財務比率。", icon: BarChart3 },
            { term: "本地證券業務", desc: "如果您需要辦理越南本地證券相關業務，我也樂意提供在地協助。", icon: BriefcaseBusiness, fullWidth: true },
        ],
        contactTitle: "取得聯絡",
        contactText: "如果你對越南資本市場有研究興趣，或者需要業務協助，歡迎隨時聯絡我。我更希望將本站作為一個分享內容，與關注越南證券市場討論、共同交流學習的窗口。",
        phoneLabel: "聯絡電話",
        wechatLabel: "微信聯絡（複製微信號）",
        qrDesc: "掃二維碼，新增我為朋友",
    },
};

function copyForLanguage(language: Language): AboutCopy {
    return language === "tw" ? aboutCopy.tw : aboutCopy.cn;
}

export default function AboutMePage() {
    const language = useLanguageStore((state) => state.language);
    const copy = copyForLanguage(language);

    return (
        <div data-page-scroll="true" className="min-h-0 flex-1 overflow-y-auto bg-[#0c0f0f] text-[#e2e2e2]">
            <div className="mx-auto max-w-6xl px-4 py-8 md:px-8 md:py-10">
                <header className="border-b border-[#514532] pb-6">
                    <div className="mb-3 inline-flex items-center border border-[#806a3e] bg-[#1f1a12] px-3 py-1 text-xs font-semibold text-[#ffdca1]">
                        {copy.badge}
                    </div>
                    <h1 className="text-3xl font-semibold tracking-normal text-[#f4e7c8] md:text-4xl">{copy.title}</h1>
                    <p className="mt-3 max-w-3xl text-sm leading-7 text-[#d5c4ab] md:text-base">{copy.subtitle}</p>
                </header>

                <div className="grid gap-8 py-8 lg:grid-cols-[minmax(0,1.55fr)_minmax(300px,0.75fr)]">
                    <main className="space-y-8">
                        <section>
                            <h2 className="text-xl font-semibold text-[#ffdca1]">{copy.greeting}</h2>
                            <p className="mt-3 text-sm leading-7 text-[#e2e2e2] md:text-base">{copy.intro}</p>
                        </section>

                        <section>
                            <h2 className="text-xl font-semibold text-[#ffdca1]">{copy.bioTitle}</h2>
                            <ul className="mt-4 space-y-3">
                                {copy.credentials.map((credential) => (
                                    <li key={credential} className="flex gap-3 text-sm leading-6 text-[#e2e2e2]">
                                        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[#ffb800]" />
                                        <span>{credential}</span>
                                    </li>
                                ))}
                            </ul>
                        </section>

                        <section>
                            <h2 className="text-xl font-semibold text-[#ffdca1]">{copy.sharingTitle}</h2>
                            <p className="mt-3 text-sm leading-7 text-[#e2e2e2] md:text-base">{copy.sharingDesc}</p>
                            <div className="mt-5 grid gap-4 md:grid-cols-2">
                                {copy.offers.map((offer) => {
                                    const Icon = offer.icon;
                                    return (
                                        <article
                                            key={offer.term}
                                            className={`border border-[#2a2a2a] bg-[#121414] p-4 ${offer.fullWidth ? "md:col-span-2" : ""}`}
                                        >
                                            <div className="flex items-center gap-2 text-[#ffdca1]">
                                                <Icon className="h-4 w-4" />
                                                <h3 className="text-sm font-semibold">{offer.term}</h3>
                                            </div>
                                            <p className="mt-2 text-sm leading-6 text-[#d5c4ab]">{offer.desc}</p>
                                        </article>
                                    );
                                })}
                            </div>
                        </section>
                    </main>

                    <aside className="lg:sticky lg:top-[56px] lg:self-start">
                        <div className="border border-[#514532] bg-[#141616] p-5">
                            <h2 className="text-lg font-semibold text-[#ffdca1]">{copy.contactTitle}</h2>
                            <p className="mt-3 text-sm leading-6 text-[#d5c4ab]">{copy.contactText}</p>

                            <div className="my-5 border-t border-[#2a2a2a]" />

                            <div className="space-y-4">
                                <div>
                                    <div className="flex items-center gap-2 text-xs text-[#d5c4ab]">
                                        <Phone className="h-4 w-4" />
                                        <span>{copy.phoneLabel}</span>
                                    </div>
                                    <a href="tel:+84933965123" className="mt-1 block text-base font-semibold text-[#e2e2e2] hover:text-[#ffb800]">
                                        +84 933 965 123
                                    </a>
                                </div>

                                <div>
                                    <div className="flex items-center gap-2 text-xs text-[#d5c4ab]">
                                        <MessageCircle className="h-4 w-4" />
                                        <span>{copy.wechatLabel}</span>
                                    </div>
                                    <div className="mt-1 select-all text-base font-semibold text-[#e2e2e2]">qingyu2611</div>
                                </div>
                            </div>

                            <div className="mt-5 border-t border-dashed border-[#514532] pt-5 text-center">
                                <img
                                    src="/wechat-qr.png"
                                    alt="WeChat QR Code"
                                    className="mx-auto h-40 w-40 border border-[#2a2a2a] bg-white object-contain p-2"
                                />
                                <p className="mt-2 text-xs text-[#d5c4ab]">{copy.qrDesc}</p>
                            </div>
                        </div>
                    </aside>
                </div>
            </div>
        </div>
    );
}
