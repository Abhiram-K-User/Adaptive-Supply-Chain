interface BrandLogoProps {
  className?: string;
}

/** Ink tile with a lime corridor line between two terminals, plus the wordmark. */
export function BrandLogo({ className = "" }: BrandLogoProps) {
  return (
    <div
      className={`flex select-none items-center gap-2.5 ${className}`}
      title="ASCI: Adaptive Supply Chain Intelligence"
    >
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="9" fill="#1B1B18" />
        <path
          d="M7 21.5 C12 21.5 12 10.5 16.5 10.5 S21 21.5 25 21.5"
          stroke="#D4EE5E"
          strokeWidth="2.6"
          fill="none"
          strokeLinecap="round"
        />
        <circle cx="7" cy="21.5" r="2.4" fill="#FBFAF6" />
        <circle cx="25" cy="21.5" r="2.4" fill="#FBFAF6" />
      </svg>
      <span className="leading-none">
        <span className="text-[15px] font-semibold tracking-tight text-ink-primary">asci</span>
        <span className="font-display text-[17px] italic text-olive-600"> corridor desk</span>
      </span>
    </div>
  );
}

export default BrandLogo;
