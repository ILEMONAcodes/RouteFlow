import { ReactNode } from "react";

export default function RiderLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark">
      {children}
    </div>
  );
}