"use client";

import React, { useId, useRef, useState } from 'react';

interface DataLensLogoProps {
  size?: 'sm' | 'md' | 'lg';
  showTagline?: boolean;
  animated?: boolean;
  className?: string;
}

const SIZE_CONFIG = {
  sm: {
    box: 34,
    titleClass: 'text-[16px]',
    taglineClass: 'text-[8.5px]',
    gapClass: 'gap-2.5',
  },
  md: {
    box: 42,
    titleClass: 'text-[20px]',
    taglineClass: 'text-[9.5px]',
    gapClass: 'gap-3',
  },
  lg: {
    box: 52,
    titleClass: 'text-[26px]',
    taglineClass: 'text-[10.5px]',
    gapClass: 'gap-3.5',
  },
} as const;

export function DataLensLogo({
  size = 'md',
  showTagline = false,
  animated = true,
  className = '',
}: DataLensLogoProps) {
  const uid = useId().replace(/:/g, '');
  const containerRef = useRef<HTMLDivElement>(null);
  const [pointer, setPointer] = useState<{ x: number; y: number; active: boolean }>({
    x: 0,
    y: 0,
    active: false,
  });

  const cfg = SIZE_CONFIG[size];

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!animated || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
    const clamp = (v: number) => Math.max(-1, Math.min(1, v));
    setPointer({ x: clamp(nx), y: clamp(ny), active: true });
  };

  const handleMouseLeave = () => {
    if (!animated) return;
    setPointer({ x: 0, y: 0, active: false });
  };

  const outerGradId = `dl-ap-out-${uid}`;
  const bladeGradId = `dl-ap-blade-${uid}`;
  const starGradId = `dl-ap-star-${uid}`;

  const tiltX = animated && pointer.active ? (-pointer.y * 8).toFixed(2) : '0';
  const tiltY = animated && pointer.active ? (pointer.x * 10).toFixed(2) : '0';
  const starShiftX = animated && pointer.active ? (pointer.x * 2.0).toFixed(2) : '0';
  const starShiftY = animated && pointer.active ? (pointer.y * 1.8).toFixed(2) : '0';

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      aria-label="DataLens AI"
      className={`group/logo relative inline-flex select-none items-center ${cfg.gapClass} ${className}`}
    >
      <div
        className="relative flex shrink-0 items-center justify-center"
        style={{ width: cfg.box, height: cfg.box, perspective: '240px' }}
      >
        {animated && (
          <span
            aria-hidden="true"
            className="pointer-events-none absolute -inset-1.5 rounded-full opacity-0 blur-md transition-opacity duration-300 group-hover/logo:opacity-80"
            style={{
              background:
                'radial-gradient(circle at 60% 50%, rgba(6,182,212,0.35), rgba(16,185,129,0.28), rgba(132,204,22,0.22), transparent 72%)',
            }}
          />
        )}

        <svg
          width={cfg.box}
          height={cfg.box}
          viewBox="0 0 46 42"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          style={{
            transform: animated
              ? `rotateX(${tiltX}deg) rotateY(${tiltY}deg) scale(${pointer.active ? 1.06 : 1})`
              : undefined,
            transition: pointer.active
              ? 'transform 90ms ease-out'
              : 'transform 320ms cubic-bezier(0.22, 1, 0.36, 1)',
            transformStyle: 'preserve-3d',
          }}
          className="relative overflow-visible drop-shadow-[0_3px_10px_rgba(6,182,212,0.22)]"
        >
          <defs>
            <linearGradient id={outerGradId} x1="10" y1="4" x2="39" y2="38" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#0284C7" />
              <stop offset="50%" stopColor="#06B6D4" />
              <stop offset="100%" stopColor="#10B981" />
            </linearGradient>
            <linearGradient id={bladeGradId} x1="16" y1="10" x2="34" y2="32" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#0F172A" />
              <stop offset="100%" stopColor="#0E7490" />
            </linearGradient>
            <linearGradient id={starGradId} x1="20" y1="14" x2="29" y2="28" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#A3E635" />
              <stop offset="100%" stopColor="#10B981" />
            </linearGradient>
          </defs>

          {/* Left Data Pixel Squares */}
          <rect x="2" y="13" width="3.5" height="3.5" rx="0.7" fill="#0EA5E9" />
          <rect x="6.5" y="10" width="3.2" height="3.2" rx="0.7" fill="#06B6D4" />
          <rect x="3.8" y="18.5" width="3.8" height="3.8" rx="0.7" fill="#14B8A6" />
          <rect x="7.8" y="22" width="3.4" height="3.4" rx="0.7" fill="#22C55E" />

          {/* Structural Midnight D Spine */}
          <path d="M 11 5 L 17.5 8 L 17.5 34 L 11 37 Z" fill="#0F172A" />

          {/* Outer Aperture D Curve */}
          <path
            d="M 11 5 L 22 5 C 33 5 40 11.8 40 21 C 40 30.2 33 37 22 37 L 11 37 L 17.5 30.5 L 22.5 30.5 C 29 30.5 33 26.5 33 21 C 33 15.5 29 11.5 22.5 11.5 L 17.5 11.5 Z"
            fill={`url(#${outerGradId})`}
          />

          {/* Inner Aperture Chamber */}
          <circle cx="24.5" cy="21" r="8" fill={`url(#${bladeGradId})`} />

          {/* Glowing Lime-Emerald 4-Point Sparkle */}
          <g
            style={{
              transform: `translate(${starShiftX}px, ${starShiftY}px)`,
              transition: pointer.active ? 'transform 80ms ease-out' : 'transform 340ms cubic-bezier(0.22, 1, 0.36, 1)',
            }}
          >
            <path
              d="M 24.5 13.8 L 26.4 19.1 L 31.7 21 L 26.4 22.9 L 24.5 28.2 L 22.6 22.9 L 17.3 21 L 22.6 19.1 Z"
              fill={`url(#${starGradId})`}
            />
            <circle cx="24.5" cy="21" r="1.4" fill="#FFFFFF" />
          </g>
        </svg>
      </div>

      {/* Wordmark + Outlined AI Badge */}
      <div className="flex flex-col leading-none">
        <div className="flex items-center gap-1.5">
          <span className={`font-extrabold tracking-[-0.03em] text-[#0F172A] ${cfg.titleClass}`}>
            Data
            <span className="bg-gradient-to-r from-[#0284C7] via-[#06B6D4] to-[#10B981] bg-clip-text text-transparent">
              Lens
            </span>
          </span>
          <span className="px-1.5 py-[2px] rounded-md border-[1.5px] border-[#06B6D4] text-[10px] font-black tracking-wider text-[#0F172A]">
            AI
          </span>
        </div>

        {showTagline && (
          <span className={`mt-1 font-semibold tracking-[0.06em] text-slate-500 ${cfg.taglineClass}`}>
            See Data. Discover Insights.
          </span>
        )}
      </div>
    </div>
  );
}
