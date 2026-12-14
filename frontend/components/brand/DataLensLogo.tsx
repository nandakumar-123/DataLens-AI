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

  const dGradId = `dl-d-${uid}`;
  const barGradId = `dl-bar-${uid}`;
  const orbitGradId = `dl-orb-${uid}`;

  const tiltX = animated && pointer.active ? (-pointer.y * 8).toFixed(2) : '0';
  const tiltY = animated && pointer.active ? (pointer.x * 10).toFixed(2) : '0';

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
                'radial-gradient(circle at 60% 50%, rgba(0,212,255,0.35), rgba(0,102,255,0.28), rgba(139,92,246,0.25), transparent 72%)',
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
          className="relative overflow-visible drop-shadow-[0_3px_10px_rgba(0,102,255,0.22)]"
        >
          <defs>
            <linearGradient id={dGradId} x1="6" y1="4" x2="36" y2="38" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#00D4FF" />
              <stop offset="48%" stopColor="#0066FF" />
              <stop offset="100%" stopColor="#8B5CF6" />
            </linearGradient>
            <linearGradient id={barGradId} x1="15" y1="14" x2="26" y2="28" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#0066FF" />
              <stop offset="100%" stopColor="#1E1B4B" />
            </linearGradient>
            <linearGradient id={orbitGradId} x1="4" y1="30" x2="40" y2="10" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#00D4FF" />
              <stop offset="100%" stopColor="#0066FF" />
            </linearGradient>
          </defs>

          {/* Outer D Ribbon */}
          <path
            d="M 7 5 L 21 5 C 31.5 5 37.5 11.2 37.5 21 C 37.5 30.8 31.5 37 21 37 L 7 37 L 7 5 Z"
            fill={`url(#${dGradId})`}
          />
          {/* Inner White Window */}
          <path
            d="M 13.5 11.2 L 20.5 11.2 C 26.8 11.2 30.2 15.2 30.2 21 C 30.2 26.8 26.8 30.8 20.5 30.8 L 13.5 30.8 Z"
            fill="#FFFFFF"
          />
          {/* 3 Rising Analytics Bars */}
          <rect x="15.8" y="21.5" width="3.2" height="7" rx="0.8" fill={`url(#${barGradId})`} />
          <rect x="20.4" y="18" width="3.2" height="10.5" rx="0.8" fill={`url(#${barGradId})`} />
          <rect x="25" y="14.2" width="3.2" height="14.3" rx="0.8" fill={`url(#${barGradId})`} />

          {/* Sweeping Orbital Swoosh + Sphere */}
          <path
            d="M 4 27.5 C 8 34 29 29 39.5 12"
            stroke={`url(#${orbitGradId})`}
            strokeWidth="2.8"
            strokeLinecap="round"
            fill="none"
          />
          <circle cx="40.2" cy="11" r="2.6" fill="#0066FF" />
          <circle cx="39.5" cy="10.3" r="0.9" fill="#00D4FF" />
        </svg>
      </div>

      {/* Wordmark + Flanked Tagline */}
      <div className="flex flex-col leading-none">
        <div className={`font-extrabold tracking-[-0.03em] ${cfg.titleClass}`}>
          <span className="text-[#1E1B4B]">DataLens </span>
          <span
            className="bg-clip-text text-transparent"
            style={{ backgroundImage: 'linear-gradient(135deg, #00D4FF 0%, #0066FF 50%, #8B5CF6 100%)' }}
          >
            AI
          </span>
        </div>

        {showTagline && (
          <div className={`mt-1 flex items-center gap-1.5 font-semibold tracking-[0.05em] text-slate-600 ${cfg.taglineClass}`}>
            <span className="h-[1px] w-3 bg-gradient-to-r from-cyan-400 to-blue-600" />
            <span>See Data. Discover Insights.</span>
            <span className="h-[1px] w-3 bg-gradient-to-r from-blue-600 to-violet-500" />
          </div>
        )}
      </div>
    </div>
  );
}
