import { brand, ink } from "../../theme";

interface BrandLogoProps {
  className?: string;
  compact?: boolean;
}

/** Ink tile with a green corridor line between two terminals, plus the wordmark. */
export function BrandLogo({ className = "", compact = false }: BrandLogoProps) {
  return (
    <div
      className={`flex select-none items-center gap-2.5 ${className}`}
      title="ASCI: Adaptive Supply Chain Intelligence"
    >
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="8" fill={ink.primary} />
        <path
          d="M7 21.5 C12 21.5 12 10.5 16.5 10.5 S21 21.5 25 21.5"
          stroke={brand.green}
          strokeWidth="2.6"
          fill="none"
          strokeLinecap="round"
        />
        <circle cx="7" cy="21.5" r="2.4" fill="#FFFFFF" />
        <circle cx="25" cy="21.5" r="2.4" fill="#FFFFFF" />
      </svg>
      {!compact && (
        <span className="flex items-baseline gap-1.5 leading-none">
          <span className="text-[16px] font-bold tracking-tight text-ink-primary">asci</span>
          <span className="hidden text-[14px] font-medium text-ink-muted sm:inline">corridor desk</span>
        </span>
      )}
    </div>
  );
}

export default BrandLogo;
