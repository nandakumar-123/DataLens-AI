"use client";

import React, { useEffect, useState } from 'react';

type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger' | 'success';
type ButtonSize = 'sm' | 'md' | 'lg';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  isLoading?: boolean;
}

export function Button({ 
  children, 
  variant = 'primary', 
  size = 'md',
  isLoading = false, 
  className = '', 
  disabled,
  onClick,
  ...props 
}: ButtonProps) {
  const [idleNudge, setIdleNudge] = useState(false);

  useEffect(() => {
    if (disabled || isLoading) {
      return;
    }

    let timer: ReturnType<typeof setTimeout>;
    const resetTimer = () => {
      setIdleNudge(false);
      clearTimeout(timer);
      timer = setTimeout(() => {
        setIdleNudge(true);
      }, 20000);
    };

    resetTimer();
    const events = ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll'];
    events.forEach((ev) => window.addEventListener(ev, resetTimer, { passive: true }));

    return () => {
      clearTimeout(timer);
      events.forEach((ev) => window.removeEventListener(ev, resetTimer));
    };
  }, [variant, disabled, isLoading]);

  const baseStyles = "inline-flex items-center justify-center font-semibold cursor-pointer transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-offset-2 active:scale-[0.985] disabled:opacity-50 disabled:pointer-events-none rounded-lg";
  
  const sizes = {
    sm: "px-3 py-1.5 text-sm",
    md: "px-4 py-2 text-sm",
    lg: "px-6 py-3 text-base"
  };
  
  const variants = {
    primary: "bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-xs hover:from-blue-700 hover:to-indigo-700 hover:shadow-md focus:ring-indigo-500",
    secondary: "bg-slate-100 text-slate-800 border border-slate-200 hover:bg-indigo-50 hover:text-indigo-700 hover:border-indigo-200 focus:ring-indigo-500",
    outline: "border border-slate-300 bg-slate-50/90 text-slate-700 shadow-2xs hover:bg-indigo-50 hover:text-indigo-700 hover:border-indigo-300 hover:shadow-xs focus:ring-indigo-500",
    ghost: "bg-transparent text-slate-700 hover:bg-slate-100 hover:text-indigo-700 focus:ring-slate-400",
    danger: "bg-rose-600 text-white shadow-xs hover:bg-rose-700 hover:shadow-sm focus:ring-rose-500",
    success: "bg-emerald-600 text-white shadow-xs hover:bg-emerald-700 hover:shadow-sm focus:ring-emerald-500"
  };

  const nudgeStyles =
    idleNudge && !disabled && !isLoading
      ? "ring-2 ring-amber-400 animate-pulse shadow-[0_0_20px_rgba(251,191,36,0.55)]"
      : "";

  return (
    <button 
      className={`${baseStyles} ${sizes[size]} ${variants[variant]} ${nudgeStyles} ${className}`}
      disabled={disabled || isLoading}
      onClick={(e) => {
        setIdleNudge(false);
        onClick?.(e);
      }}
      {...props}
    >
      {isLoading && (
        <svg className="animate-spin -ml-1 mr-2 h-4 w-4 text-current" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
        </svg>
      )}
      {!isLoading && idleNudge && (
        <svg
          className="w-4 h-4 mr-1.5 text-amber-200 animate-bounce shrink-0"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          aria-label="Action waiting"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      )}
      {children}
    </button>
  );
}