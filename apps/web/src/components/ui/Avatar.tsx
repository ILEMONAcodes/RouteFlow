"use client";

import { clsx } from "clsx";
import { User } from "@phosphor-icons/react";

export interface AvatarProps {
  src?: string | null;
  alt?: string;
  size?: "sm" | "md" | "lg" | "xl";
  className?: string;
}

const sizeClasses = {
  sm: "w-8 h-8 text-xs",
  md: "w-10 h-10 text-sm",
  lg: "w-12 h-12 text-base",
  xl: "w-16 h-16 text-lg",
};

export function Avatar({ src, alt, size = "md", className }: AvatarProps) {
  return (
    <div
      className={clsx(
        "rounded-full bg-raised-light dark:bg-raised-dark overflow-hidden flex items-center justify-center",
        "flex-shrink-0",
        sizeClasses[size],
        className
      )}
      role="img"
      aria-label={alt || "User avatar"}
    >
      {src ? (
        <img src={src} alt={alt || ""} className="w-full h-full object-cover" />
      ) : (
        <User size={size === "sm" ? 16 : size === "md" ? 20 : size === "lg" ? 24 : 32} weight="bold" className="text-muted-light dark:text-muted-dark" />
      )}
    </div>
  );
}

export interface AvatarGroupProps {
  avatars: Array<{ src?: string; alt: string }>;
  max?: number;
  size?: "sm" | "md" | "lg";
  className?: string;
}

export function AvatarGroup({ avatars, max = 4, size = "md", className }: AvatarGroupProps) {
  const visible = avatars.slice(0, max);
  const remaining = avatars.length - max;

  return (
    <div className={clsx("flex -space-x-2", className)} role="group" aria-label={`${avatars.length} users`}>
      {visible.map((avatar, index) => (
        <Avatar key={index} src={avatar.src} alt={avatar.alt} size={size} className="border-2 border-surface-light dark:border-surface-dark" />
      ))}
      {remaining > 0 && (
        <div
          className={clsx(
            "rounded-full bg-accent-light text-white flex items-center justify-center font-semibold border-2 border-surface-light dark:border-surface-dark",
            sizeClasses[size]
          )}
        >
          +{remaining}
        </div>
      )}
    </div>
  );
}