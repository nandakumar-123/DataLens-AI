"use client";

import React, { useId } from 'react';

interface AiProviderLogoProps {
  provider: string;
  size?: number;
  className?: string;
}

export function AiProviderLogo({ provider, size = 20, className = '' }: AiProviderLogoProps) {
  const uid = useId().replace(/:/g, '');
  const key = (provider || 'auto').toLowerCase();

  // Google Gemini — Iconic 4-pointed curved sparkle star with signature gradient
  if (key === 'gemini' || key.startsWith('gemini')) {
    const gradId = `gemini-grad-${uid}`;
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-label="Google Gemini">
        <defs>
          <linearGradient id={gradId} x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#1C7DF7" />
            <stop offset="45%" stopColor="#7C5CFF" />
            <stop offset="80%" stopColor="#D96570" />
            <stop offset="100%" stopColor="#38BDF8" />
          </linearGradient>
        </defs>
        <path
          d="M12 1.5C12.55 7.45 16.55 11.45 22.5 12C16.55 12.55 12.55 16.55 12 22.5C11.45 16.55 7.45 12.55 1.5 12C7.45 11.45 11.45 7.45 12 1.5Z"
          fill={`url(#${gradId})`}
        />
      </svg>
    );
  }

  // Mistral AI — Signature pixel-block 'M' warm flame mosaic
  if (key === 'mistral') {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-label="Mistral AI">
        <rect x="2" y="3" width="4" height="3.5" fill="#FFD800" />
        <rect x="18" y="3" width="4" height="3.5" fill="#FFD800" />
        <rect x="2" y="6.5" width="8" height="3.5" fill="#FFAF00" />
        <rect x="14" y="6.5" width="8" height="3.5" fill="#FFAF00" />
        <rect x="2" y="10" width="20" height="3.5" fill="#FF8205" />
        <rect x="2" y="13.5" width="4" height="3.5" fill="#FA500F" />
        <rect x="10" y="13.5" width="4" height="3.5" fill="#FA500F" />
        <rect x="18" y="13.5" width="4" height="3.5" fill="#FA500F" />
        <rect x="1" y="17" width="6" height="3.5" fill="#E10500" />
        <rect x="17" y="17" width="6" height="3.5" fill="#E10500" />
      </svg>
    );
  }

  // Groq — Signature coral-orange high-speed hexagonal spark emblem
  if (key === 'groq') {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-label="Groq">
        <rect x="2" y="2" width="20" height="20" rx="6" fill="#F55036" />
        <path
          d="M12 6.5C8.96 6.5 6.5 8.96 6.5 12C6.5 15.04 8.96 17.5 12 17.5C14.7 17.5 16.95 15.55 17.41 12.98H12V10.7H19.45C19.55 11.12 19.6 11.55 19.6 12C19.6 16.2 16.2 19.6 12 19.6C7.8 19.6 4.4 16.2 4.4 12C4.4 7.8 7.8 4.4 12 4.4C14.08 4.4 15.96 5.23 17.34 6.58L15.72 8.2C14.76 7.25 13.45 6.5 12 6.5Z"
          fill="#FFFFFF"
        />
      </svg>
    );
  }

  // xAI Grok — Iconic dark orbital ring & diagonal slash
  if (key === 'grok') {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-label="xAI Grok">
        <rect x="2" y="2" width="20" height="20" rx="6" fill="#0F172A" />
        <circle cx="12" cy="12" r="5.8" stroke="#F8FAFC" strokeWidth="2" />
        <path d="M7.2 17.2L17.4 6.4" stroke="#F8FAFC" strokeWidth="2.1" strokeLinecap="round" />
      </svg>
    );
  }

  // Auto Smart Fallback — Multi-model prism emblem
  const autoGradId = `auto-grad-${uid}`;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-label="Auto Smart Fallback">
      <defs>
        <linearGradient id={autoGradId} x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#2563EB" />
          <stop offset="50%" stopColor="#4F46E5" />
          <stop offset="100%" stopColor="#10B981" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="20" height="20" rx="6" fill={`url(#${autoGradId})`} />
      <path d="M12 6L14.2 10.6L19 12L14.2 13.4L12 18L9.8 13.4L5 12L9.8 10.6L12 6Z" fill="#FFFFFF" />
    </svg>
  );
}
