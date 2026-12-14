"use client";

import { forwardRef, ReactNode, useEffect } from "react";
import { clsx } from "clsx";
import { createPortal } from "react-dom";
import { X } from "@phosphor-icons/react";

export interface SheetProps {
  isOpen: boolean;
  onClose: () => void;
  children: ReactNode;
  title?: string;
  subtitle?: string;
  className?: string;
  snapPoints?: string[];
  defaultSnap?: number;
}

export const Sheet = forwardRef<HTMLDivElement, SheetProps>(
  ({ isOpen, onClose, children, title, subtitle, className, snapPoints = ["25%", "50%", "75%", "100%"], defaultSnap = 1 }, ref) => {
    if (!isOpen) return null;

    useEffect(() => {
      const handleEscape = (e: KeyboardEvent) => {
        if (e.key === "Escape") onClose();
      };
      document.addEventListener("keydown", handleEscape);
      document.body.style.overflow = "hidden";
      return () => {
        document.removeEventListener("keydown", handleEscape);
        document.body.style.overflow = "";
      };
    }, [onClose]);

    const content = (
      <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-labelledby={title ? "sheet-title" : undefined}>
        <div
          className="absolute inset-0 bg-black/50 backdrop-blur-sm"
          onClick={onClose}
          aria-hidden="true"
        />
        <div
          ref={ref}
          className={clsx(
            "fixed bottom-0 left-0 right-0 bg-surface-light dark:bg-surface-dark rounded-t-[16px] shadow-sheet",
            "transition-transform duration-300 ease-out",
            "max-h-[90vh] flex flex-col",
            className
          )}
          style={{ transform: "translateY(0)" }}
        >
          <div className="flex items-center justify-between px-4 py-3 border-b border-muted-light/20 dark:border-muted-dark/20">
            <div>
              {title && (
                <h2 id="sheet-title" className="text-lg font-semibold text-text-light dark:text-text-dark">
                  {title}
                </h2>
              )}
              {subtitle && (
                <p className="text-sm text-muted-light dark:text-muted-dark mt-0.5">{subtitle}</p>
              )}
            </div>
            <button
              onClick={onClose}
              className="p-2 rounded-full hover:bg-raised-light dark:hover:bg-raised-dark transition-colors"
              aria-label="Close sheet"
            >
              <X size={24} weight="bold" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-4">{children}</div>
        </div>
      </div>
    );

    if (typeof window === "undefined") return null;
    return createPortal(content, document.body);
  }
);

Sheet.displayName = "Sheet";

export interface DraggableSheetProps extends Omit<SheetProps, "snapPoints" | "defaultSnap"> {
  snapPoints?: number[];
  defaultSnap?: number;
}

export const DraggableSheet = forwardRef<HTMLDivElement, DraggableSheetProps>(
  ({ isOpen, onClose, children, title, subtitle, className, snapPoints = [0.25, 0.5, 0.75, 1], defaultSnap = 1 }, ref) => {
    if (!isOpen) return null;

    // Simplified version - full implementation would use useGesture from @use-gesture/react
    // For now, just render a basic sheet
    return (
      <Sheet isOpen={isOpen} onClose={onClose} title={title} subtitle={subtitle} className={className}>
        {children}
      </Sheet>
    );
  }
);

DraggableSheet.displayName = "DraggableSheet";