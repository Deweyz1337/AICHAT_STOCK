interface FlagIconProps {
    code: string;
    size?: number;
    className?: string;
}

export function FlagIcon({ code, size = 20, className = '' }: FlagIconProps) {
    return (
        <img
            src={`https://flagcdn.com/w${size}/${code.toLowerCase()}.png`}
            srcSet={`https://flagcdn.com/w${size * 2}/${code.toLowerCase()}.png 2x`}
            width={size}
            alt=""
            className={`inline-block rounded-sm ${className}`}
            loading="lazy"
        />
    );
}
