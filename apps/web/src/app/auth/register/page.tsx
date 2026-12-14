"use client";

import { Suspense } from "react";
import { RegisterPage } from "./RegisterPage";

export default function RegisterPageWrapper() {
  return (
    <Suspense fallback={
      <div className="min-h-screen bg-surface-light dark:bg-surface-dark flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-4 border-accent-light border-t-transparent" />
      </div>
    }>
      <RegisterPage />
    </Suspense>
  );
}