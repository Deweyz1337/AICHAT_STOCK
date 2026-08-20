import { useState, useRef, useEffect } from 'react';
import { ShieldCheck, X, Loader2, RefreshCw } from 'lucide-react';
import { apiClient } from '../../lib/api/client';
import { useLanguageStore, t } from '../../lib/store/languageStore';

interface OTPVerifyResponse {
    access?: string;
    user?: { id: number; email: string; username: string };
    reset_token?: string;
    [key: string]: unknown;
}

interface OTPModalProps {
    purpose: string;
    email?: string;
    tempToken?: string;
    onSuccess: (data: OTPVerifyResponse) => void;
    onClose: () => void;
}

export function OTPModal({ purpose, email, tempToken, onSuccess, onClose }: OTPModalProps) {
    const language = useLanguageStore(state => state.language);
    const [digits, setDigits] = useState(['', '', '', '', '', '']);
    const [error, setError] = useState('');
    const [verifying, setVerifying] = useState(false);
    const [resendCooldown, setResendCooldown] = useState(60);
    const [resending, setResending] = useState(false);
    const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
    const cooldownEndRef = useRef(Date.now() + 60_000);

    // Timestamp-based cooldown — immune to tab throttling
    const isCooldownActive = resendCooldown > 0;
    useEffect(() => {
        if (!isCooldownActive) return;
        const tick = () => {
            const remaining = Math.ceil((cooldownEndRef.current - Date.now()) / 1000);
            setResendCooldown(remaining > 0 ? remaining : 0);
        };
        const timer = setInterval(tick, 500);
        // Also recalculate on visibility change (tab switch back)
        const onVisible = () => { if (document.visibilityState === 'visible') tick(); };
        document.addEventListener('visibilitychange', onVisible);
        return () => { clearInterval(timer); document.removeEventListener('visibilitychange', onVisible); };
    }, [isCooldownActive]);

    // Focus first input on mount
    useEffect(() => {
        inputRefs.current[0]?.focus();
    }, []);

    const handleChange = (index: number, value: string) => {
        if (!/^\d*$/.test(value)) return;
        const newDigits = [...digits];
        newDigits[index] = value.slice(-1);
        setDigits(newDigits);
        setError('');

        // Auto-focus next
        if (value && index < 5) {
            inputRefs.current[index + 1]?.focus();
        }

        // Auto-submit when all 6 digits filled
        if (value && index === 5 && newDigits.every(d => d !== '')) {
            handleVerify(newDigits.join(''));
        }
    };

    const handleKeyDown = (index: number, e: React.KeyboardEvent) => {
        if (e.key === 'Backspace' && !digits[index] && index > 0) {
            inputRefs.current[index - 1]?.focus();
        }
    };

    const handlePaste = (e: React.ClipboardEvent) => {
        e.preventDefault();
        const pastedData = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6);
        if (pastedData.length === 6) {
            const newDigits = pastedData.split('');
            setDigits(newDigits);
            inputRefs.current[5]?.focus();
            handleVerify(pastedData);
        }
    };

    const handleVerify = async (code: string) => {
        setVerifying(true);
        setError('');
        try {
            const payload: Record<string, string> = { code, purpose };
            if (tempToken) payload.temp_token = tempToken;
            if (email) {
                payload[purpose === 'password_reset' ? 'login' : 'email'] = email;
            }

            const res = await apiClient.post('/auth/otp/verify/', payload);
            onSuccess(res.data);
        } catch (err: unknown) {
            const axiosErr = err as { response?: { data?: { detail?: string } } };
            const msg = axiosErr?.response?.data?.detail || 'Verification failed';
            setError(msg);
            setDigits(['', '', '', '', '', '']);
            inputRefs.current[0]?.focus();
        } finally {
            setVerifying(false);
        }
    };

    const handleResend = async () => {
        if (resendCooldown > 0) return;
        setResending(true);
        try {
            const payload: Record<string, string> = { purpose };
            if (tempToken) payload.temp_token = tempToken;
            if (email) {
                payload[purpose === 'password_reset' ? 'login' : 'email'] = email;
            }
            await apiClient.post('/auth/otp/send/', payload);
            cooldownEndRef.current = Date.now() + 60_000;
            setResendCooldown(60);
            setError('');
        } catch (err: unknown) {
            const axiosErr = err as { response?: { data?: { detail?: string } } };
            setError(axiosErr?.response?.data?.detail || 'Failed to resend');
        } finally {
            setResending(false);
        }
    };

    const purposeLabels: Record<string, string> = {
        '2fa_enable': t('otp.purpose2faEnable', language) || 'bật xác thực 2 bước',
        '2fa_disable': t('otp.purpose2faDisable', language) || 'tắt xác thực 2 bước',
        'login_verify': t('otp.purposeLogin', language) || 'xác thực đăng nhập',
        'password_reset': t('otp.purposeReset', language) || 'đặt lại mật khẩu',
        'email_verify': t('otp.purposeEmailVerify', language) || 'xác thực email',
        'password_change': t('otp.purposePasswordChange', language) || 'đổi mật khẩu',
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
            <div className="bg-card border border-border/30 rounded-2xl shadow-2xl w-full max-w-md mx-4 p-6 relative">
                {/* Close button */}
                <button
                    onClick={onClose}
                    className="absolute top-4 right-4 text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
                >
                    <X className="w-5 h-5" />
                </button>

                {/* Header */}
                <div className="flex flex-col items-center mb-6">
                    <div className="w-14 h-14 rounded-full bg-primary/20 flex items-center justify-center mb-3">
                        <ShieldCheck className="w-7 h-7 text-primary" />
                    </div>
                    <h2 className="text-lg font-bold text-foreground">
                        {t('otp.title', language) || 'Nhập mã xác thực'}
                    </h2>
                    <p className="text-sm text-muted-foreground mt-1 text-center">
                        {t('otp.description', language) || 'Mã OTP 6 số đã được gửi tới email của bạn để'}{' '}
                        <strong className="text-foreground">{purposeLabels[purpose]}</strong>
                    </p>
                </div>

                {/* 6-digit input */}
                <div className="flex justify-center gap-2.5 mb-4" onPaste={handlePaste}>
                    {digits.map((digit, i) => (
                        <input
                            key={i}
                            ref={el => { inputRefs.current[i] = el; }}
                            type="text"
                            inputMode="numeric"
                            maxLength={1}
                            value={digit}
                            onChange={e => handleChange(i, e.target.value)}
                            onKeyDown={e => handleKeyDown(i, e)}
                            autoComplete="one-time-code"
                            className={`w-12 h-14 text-center text-xl font-bold rounded-xl border-2 bg-muted/30 text-foreground focus:outline-none focus:border-primary transition-colors ${error ? 'border-destructive' : 'border-border/50'
                                }`}
                            disabled={verifying}
                        />
                    ))}
                </div>

                {/* Error */}
                {error && (
                    <p className="text-center text-sm text-destructive mb-4">{error}</p>
                )}

                {/* Verifying indicator */}
                {verifying && (
                    <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground mb-4">
                        <Loader2 className="w-4 h-4 animate-spin" />
                        {t('otp.verifying', language) || 'Đang xác thực...'}
                    </div>
                )}

                {/* Resend */}
                <div className="text-center">
                    <p className="text-xs text-muted-foreground mb-1">
                        {t('otp.noCode', language) || 'Không nhận được mã?'}
                    </p>
                    <button
                        onClick={handleResend}
                        disabled={resendCooldown > 0 || resending}
                        className="text-sm font-medium text-primary hover:text-primary/80 disabled:text-muted-foreground disabled:cursor-not-allowed transition-colors cursor-pointer inline-flex items-center gap-1.5"
                    >
                        {resending ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                            <RefreshCw className="w-3.5 h-3.5" />
                        )}
                        {resendCooldown > 0
                            ? `${t('otp.resendIn', language) || 'Gửi lại sau'} ${resendCooldown}s`
                            : t('otp.resend', language) || 'Gửi lại mã'
                        }
                    </button>
                </div>
            </div>
        </div>
    );
}
