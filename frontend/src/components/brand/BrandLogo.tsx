interface BrandLogoProps {
    className?: string;
    showText?: boolean;
    imageClassName?: string;
    textClassName?: string;
}

export function BrandLogo({
    className = '',
    showText = true,
    imageClassName = 'h-8 w-8',
    textClassName = 'font-semibold text-foreground inline',
}: BrandLogoProps) {
    return (
        <div className={`flex items-center gap-2 ${className}`}>
            <img
                src="/brand-logo.svg"
                alt="越股小潘"
                className={`${imageClassName} object-contain`}
                draggable={false}
            />
            {showText && <span className={textClassName}>越股小潘</span>}
        </div>
    );
}
