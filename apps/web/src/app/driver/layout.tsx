import { ReactNode } from "react";

export default function DriverLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark">
      {children}
    </div>
  );
}