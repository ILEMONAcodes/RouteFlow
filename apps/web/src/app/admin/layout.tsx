import { ReactNode } from "react";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark">
      {children}
    </div>
  );
}