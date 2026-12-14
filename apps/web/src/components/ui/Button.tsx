"use client";

import { forwardRef, ButtonHTMLAttributes } from "react";
import { clsx } from "clsx";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "ghost";
  size?: "sm" | "md" | "lg" | "full";
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", loading, disabled, children, ...props }, ref) => {
    const baseStyles = "inline-flex items-center justify-center font-semibold rounded-[10px] min-h-touch transition-transform duration-75 active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-offset-2";

    const variants = {
      primary: "bg-accent-light text-white hover:bg-blue-700 dark:bg-accent-dark dark:hover:bg-blue-500 focus:ring-accent-light dark:focus:ring-accent-dark",
      secondary: "bg-raised-light text-text-light hover:bg-slate-200 dark:bg-raised-dark dark:hover:bg-slate-800 dark:text-text-dark focus:ring-muted-light dark:focus:ring-muted-dark",
      danger: "bg-danger-light text-white hover:bg-red-700 dark:bg-danger-dark dark:hover:bg-red-500 focus:ring-danger-light dark:focus:ring-danger-dark",
      ghost: "bg-transparent text-text-light hover:bg-raised-light dark:hover:bg-raised-dark dark:text-text-dark focus:ring-muted-light dark:focus:ring-muted-dark",
    };

    const sizes = {
      sm: "px-3 py-2 text-sm min-h-[40px]",
      md: "px-4 py-3 text-base min-h-[48px]",
      lg: "px-6 py-4 text-lg min-h-[56px]",
      full: "w-full px-6 py-4 text-base min-h-[56px]",
    };

    return (
      <button
        ref={ref}
        className={clsx(baseStyles, variants[variant], sizes[size], className)}
        disabled={disabled || loading}
        {...props}
      >
        {loading && (
          <svg className="animate-spin -ml-1 mr-2 h-4 w-4" fill="none" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
          </svg>
        )}
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";