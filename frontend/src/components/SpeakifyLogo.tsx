import React from 'react'

interface LogoProps {
  size?: number
  showWordmark?: boolean
  showTagline?: boolean
}

export const SpeakifyLogo: React.FC<LogoProps> = ({
  size = 36,
  showWordmark = true,
  showTagline = false,
}) => {
  return (
    <div className="inline-flex items-center gap-3 select-none">
      <svg
        width={size}
        height={size}
        viewBox="0 0 48 48"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <defs>
          <linearGradient id="speakifyBubble" x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#8B5CF6" />
            <stop offset="100%" stopColor="#4F46E5" />
          </linearGradient>
        </defs>
        {/* Speech bubble outer shape */}
        <path
          d="M24 5C12.954 5 4 12.611 4 22C4 26.863 6.405 31.251 10.275 34.354L8.5 42.5L16.84 38.234C19.07 38.732 21.483 39 24 39C35.046 39 44 31.389 44 22C44 12.611 35.046 5 24 5Z"
          fill="url(#speakifyBubble)"
        />
        {/* Balanced interior audio waveform bars */}
        <rect x="13" y="19" width="3" height="6" rx="1.5" fill="#E0E7FF" />
        <rect x="18.25" y="14.5" width="3" height="15" rx="1.5" fill="#FFFFFF" />
        <rect x="23.5" y="11.5" width="3" height="21" rx="1.5" fill="#22D3EE" />
        <rect x="28.75" y="15.5" width="3" height="13" rx="1.5" fill="#FFFFFF" />
        <rect x="34" y="19" width="3" height="6" rx="1.5" fill="#E0E7FF" />
      </svg>

      {showWordmark && (
        <div className="flex flex-col">
          <span className="text-lg font-bold tracking-tight leading-none text-slate-900 dark:text-white">
            Speakify
          </span>
          {showTagline && (
            <span className="text-[11px] font-medium text-violet-500 dark:text-violet-400 mt-1 tracking-wide">
              Every Voice. Every Language. Understood.
            </span>
          )}
        </div>
      )}
    </div>
  )
}
