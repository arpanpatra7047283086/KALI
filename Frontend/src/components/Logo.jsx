import { Link } from "react-router-dom";

/**
 * Redesigned distinctive AI Robot & Document Intelligence Logo for উপলব্ধি (Upolabdhi).
 * Represents the intelligent AI assistant that reads, indexes, and answers questions.
 */
export function LogoMark({ className = "size-9", tone = "dark" }) {
  const isWorkspace = tone === "workspace";
  const isDark = tone === "dark" || isWorkspace;
  const badgeBg = isWorkspace ? "#2EE6A6" : isDark ? "#5ff2b0" : "#07110e";
  const robotHead = isDark ? "#07110e" : "#5ff2b0";
  const eyeColor = isDark ? "#5ff2b0" : "#07110e";
  const visorColor = isDark ? "#12251e" : "#e6faf0";

  return (
    <svg
      viewBox="0 0 40 40"
      className={className}
      aria-hidden="true"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
    >
      {/* Outer rounded badge */}
      <rect width="40" height="40" rx="12" fill={badgeBg} />

      {/* Subtle RAG Document layer behind robot */}
      <path
        d="M26 9H31C32.1 9 33 9.9 33 11V21C33 22.1 32.1 23 31 23H26"
        stroke={robotHead}
        strokeWidth="1.5"
        strokeLinecap="round"
        opacity="0.35"
      />

      {/* Robot Antenna / Neural Emitter */}
      <path
        d="M20 7V11"
        stroke={robotHead}
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="20" cy="6" r="2" fill={robotHead} />

      {/* Robot Head Frame */}
      <rect
        x="9"
        y="11"
        width="22"
        height="18"
        rx="7"
        fill={robotHead}
      />

      {/* Visor Area */}
      <rect
        x="12"
        y="14.5"
        width="16"
        height="9"
        rx="4.5"
        fill={visorColor}
      />

      {/* Glowing Intelligent Dual Eyes (Document & Query vectors) */}
      <circle cx="16.5" cy="19" r="2.2" fill={eyeColor} />
      <circle cx="23.5" cy="19" r="2.2" fill={eyeColor} />

      {/* Eye glint */}
      <circle cx="17.2" cy="18.3" r="0.7" fill="#ffffff" />
      <circle cx="24.2" cy="18.3" r="0.7" fill="#ffffff" />

      {/* Robot Torso / Collar hint */}
      <path
        d="M14 31C14 30.2 14.6 29.5 15.4 29.3C18.4 28.7 21.6 28.7 24.6 29.3C25.4 29.5 26 30.2 26 31V33C26 33.6 25.6 34 25 34H15C14.4 34 14 33.6 14 33V31Z"
        fill={robotHead}
        opacity="0.9"
      />

      {/* Sound / Vector processing wave bars on cheeks */}
      <line x1="6.5" y1="18" x2="7.5" y2="18" stroke={robotHead} strokeWidth="2" strokeLinecap="round" opacity="0.6" />
      <line x1="32.5" y1="18" x2="33.5" y2="18" stroke={robotHead} strokeWidth="2" strokeLinecap="round" opacity="0.6" />
    </svg>
  );
}

export default function Logo({ tone = "dark", to = "/", subtitle = true, onClick }) {
  const textColor = tone === "dark" ? "text-cream" : "text-ink";
  const subColor = tone === "dark" ? "text-cream/60" : "text-ink/60";

  return (
    <Link
      to={to}
      onClick={onClick}
      className="group flex items-center gap-3 select-none"
      aria-label="উপলব্ধি Upolabdhi — RAG Intelligent Question Answering"
    >
      <div className="relative shrink-0">
        <LogoMark
          tone={tone}
          className="size-9 transition-transform duration-500 group-hover:scale-105 group-hover:rotate-[-4deg] md:size-10"
        />
        <span
          className="absolute -top-0.5 -right-0.5 size-2 rounded-full bg-emerald ring-2 ring-ink"
          aria-hidden="true"
        />
      </div>
      <span className="flex flex-col leading-none">
        <span className={`font-bangla text-xl font-bold tracking-tight md:text-2xl ${textColor}`}>
          উপলব্ধি
        </span>
        {subtitle && (
          <span className={`mt-1 font-mono text-[9px] font-medium tracking-[0.22em] uppercase md:text-[10px] ${subColor}`}>
            Understand more
          </span>
        )}
      </span>
    </Link>
  );
}
