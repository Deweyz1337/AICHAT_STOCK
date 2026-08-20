import { Link } from "react-router-dom";
import {
    Home,
    ChevronRight,
    ShieldCheck,
    ShieldX,
    ShieldAlert,
    ShieldQuestion
} from "lucide-react";

export type StatusType = "success" | "error" | "warning" | "info";

export interface StatusPageProps {
    type: StatusType;
    title: string;
    description: string;
    breadcrumb?: {
        items: { label: string; href?: string }[];
    };
    actionLabel?: string;
    actionHref?: string;
}

export function StatusPage({
    type,
    title,
    description,
    breadcrumb,
    actionLabel = "Về trang chủ",
    actionHref = "/",
}: StatusPageProps) {
    const config = {
        success: {
            shieldIcon: ShieldCheck,
            iconColor: "text-[#3b82f6]",
            borderColor: "border-border/50",
        },
        error: {
            shieldIcon: ShieldX,
            iconColor: "text-[#ef4444]",
            borderColor: "border-border/50",
        },
        warning: {
            shieldIcon: ShieldAlert,
            iconColor: "text-[#f59e0b]",
            borderColor: "border-border/50",
        },
        info: {
            shieldIcon: ShieldQuestion,
            iconColor: "text-primary",
            borderColor: "border-border/50",
        },
    };

    const currentConfig = config[type];
    const ShieldIcon = currentConfig.shieldIcon;

    return (
        <div className="flex-1 overflow-y-auto bg-background">
            <div className="max-w-3xl mx-auto p-6 space-y-6">
                {/* Breadcrumb */}
                {breadcrumb && (
                    <nav className="flex items-center gap-2 text-sm text-muted-foreground">
                        {breadcrumb.items.map((item, index) => (
                            <div key={index} className="flex items-center gap-2">
                                {item.href ? (
                                    <Link to={item.href} className="hover:text-foreground transition-colors">
                                        {item.label}
                                    </Link>
                                ) : (
                                    <span className="text-foreground font-medium">{item.label}</span>
                                )}
                                {index < breadcrumb.items.length - 1 && (
                                    <ChevronRight className="w-4 h-4" />
                                )}
                            </div>
                        ))}
                    </nav>
                )}

                {/* Main Status Card */}
                <div className={`bg-card border ${currentConfig.borderColor} rounded-xl overflow-hidden`}>
                    <div className="p-12 text-center space-y-6">
                        {/* Shield Icon with Decorations */}
                        <div className="flex justify-center">
                            <div className="relative w-40 h-40">
                                {/* Decorative dots */}
                                <div className="absolute top-0 left-0 w-3 h-3 rounded-full bg-primary/40" />
                                <div className="absolute top-2 right-4 w-2 h-2 rounded-full bg-primary/30" />
                                <div className="absolute bottom-2 right-0 w-3 h-3 rounded-full bg-primary/35" />
                                <div className="absolute bottom-0 left-4 w-2 h-2 rounded-full bg-primary/30" />

                                {/* Plus decorations */}
                                <svg className="absolute top-0 left-1/2 -translate-x-1/2 -translate-y-2 w-4 h-4 text-primary/40" viewBox="0 0 12 12" fill="none">
                                    <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                                </svg>
                                <svg className="absolute bottom-0 right-1/3 translate-y-2 w-4 h-4 text-primary/40" viewBox="0 0 12 12" fill="none">
                                    <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                                </svg>

                                {/* X decorations */}
                                <svg className="absolute top-1/4 -right-2 w-3 h-3 text-primary/35" viewBox="0 0 12 12" fill="none">
                                    <path d="M2 2L10 10M10 2L2 10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                                </svg>
                                <svg className="absolute bottom-1/4 -left-2 w-3 h-3 text-primary/35" viewBox="0 0 12 12" fill="none">
                                    <path d="M2 2L10 10M10 2L2 10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                                </svg>

                                {/* Main Shield Icon */}
                                <div className="absolute inset-0 flex items-center justify-center">
                                    <ShieldIcon className={`w-32 h-32 ${currentConfig.iconColor}`} strokeWidth={1.5} />
                                </div>
                            </div>
                        </div>

                        {/* Title & Description */}
                        <div className="space-y-3">
                            <h1 className="text-3xl font-semibold text-foreground">{title}</h1>
                            <p className="text-base text-muted-foreground max-w-lg mx-auto leading-relaxed">
                                {description}
                            </p>
                        </div>

                        {/* Action Button */}
                        <div className="flex items-center justify-center pt-4">
                            <Link
                                to={actionHref}
                                className="px-6 py-3 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors font-medium inline-flex items-center gap-2"
                            >
                                <Home className="w-4 h-4" />
                                {actionLabel}
                            </Link>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    );
}

// Pre-configured status pages
export function PasswordResetSuccess() {
    return (
        <StatusPage
            type="success"
            title="Đổi mật khẩu thành công!"
            description="Mật khẩu của bạn đã được cập nhật. Vui lòng sử dụng mật khẩu mới cho lần đăng nhập tiếp theo."
            actionLabel="Đăng nhập"
            actionHref="/login"
            breadcrumb={{
                items: [
                    { label: "Market", href: "/" },
                    { label: "Đặt lại mật khẩu" },
                ],
            }}
        />
    );
}

export function PasswordChangeSuccess() {
    return (
        <StatusPage
            type="success"
            title="Đổi mật khẩu thành công!"
            description="Mật khẩu của bạn đã được cập nhật. Vui lòng sử dụng mật khẩu mới cho lần đăng nhập tiếp theo."
            actionLabel="Về trang cá nhân"
            actionHref="/profile"
            breadcrumb={{
                items: [
                    { label: "Market", href: "/" },
                    { label: "Hồ sơ", href: "/profile" },
                    { label: "Đổi mật khẩu" },
                ],
            }}
        />
    );
}

export function ErrorPage() {
    return (
        <StatusPage
            type="error"
            title="Đã có lỗi xảy ra"
            description="Rất tiếc, chúng tôi không thể hoàn thành yêu cầu của bạn. Vui lòng thử lại sau hoặc liên hệ bộ phận hỗ trợ."
            breadcrumb={{
                items: [
                    { label: "Market", href: "/" },
                    { label: "Lỗi" },
                ],
            }}
        />
    );
}

export function MaintenancePage() {
    return (
        <StatusPage
            type="warning"
            title="Đang bảo trì hệ thống"
            description="越股小潘 đang được nâng cấp để mang đến trải nghiệm tốt hơn. Chúng tôi sẽ quay lại sớm nhất có thể."
            breadcrumb={{
                items: [
                    { label: "Market", href: "/" },
                    { label: "Bảo trì" },
                ],
            }}
        />
    );
}

export function SessionExpired() {
    return (
        <StatusPage
            type="info"
            title="Phiên làm việc hết hạn"
            description="Phiên đăng nhập của bạn đã hết hạn vì lý do bảo mật. Vui lòng đăng nhập lại để tiếp tục."
            actionLabel="Đăng nhập lại"
            actionHref="/login"
            breadcrumb={{
                items: [
                    { label: "Market", href: "/" },
                    { label: "Phiên hết hạn" },
                ],
            }}
        />
    );
}
