"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button, Input } from "@/components/ui";
import { Phone, Envelope, Lock, Eye, EyeSlash } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import { config } from "@/lib/config";

const loginSchema = z.object({
  phone: z.string().min(11, "Enter a valid Nigerian phone number"),
  password: z.string().min(6, "Password must be at least 6 characters"),
  role: z.enum(["rider", "driver", "admin"]),
});

type LoginForm = z.infer<typeof loginSchema>;

export function LoginPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const redirect = searchParams.get("redirect") || "/";
  const { setAuth } = useAuthStore();
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const { register, handleSubmit, setValue, watch, formState: { errors } } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      role: (redirect.includes("/driver") ? "driver" : redirect.includes("/admin") ? "admin" : "rider") as "rider" | "driver" | "admin",
    },
  });

  const onSubmit = async (data: LoginForm) => {
    setLoading(true);
    setError("");

    try {
      const response = await api.post<{ access_token: string; user_id: string; role: string; is_new_user: boolean }>("/auth/otp/verify", {
        phone: data.phone.startsWith("+") ? data.phone : `+234${data.phone.replace(/^0/, "")}`,
        code: data.password, // Using password field as OTP for now
        role: data.role,
      });

      api.setAccessToken(response.access_token);
      setAuth(response.user_id, response.role as "rider" | "driver" | "admin");

      if (response.is_new_user) {
        router.push("/onboarding");
      } else {
        router.push(redirect);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || "Login failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const requestOTP = async (data: LoginForm) => {
    setLoading(true);
    setError("");

    try {
      await api.post("/auth/otp/request", {
        phone: data.phone.startsWith("+") ? data.phone : `+234${data.phone.replace(/^0/, "")}`,
        role: data.role,
      });
      setError("OTP sent to your phone. Enter it as the password.");
    } catch (err: any) {
      setError(err.response?.data?.message || "Failed to send OTP");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <Link href="/" className="inline-block mb-6">
            <span className="text-3xl font-black tracking-tight text-accent-light dark:text-accent-dark">{config.appName}</span>
          </Link>
          <h1 className="text-2xl font-bold text-text-light dark:text-text-dark mb-2">Welcome back</h1>
          <p className="text-muted-light dark:text-muted-dark">Sign in to your {redirect.includes("/driver") ? "driver" : redirect.includes("/admin") ? "admin" : "rider"} account</p>
        </div>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="flex space-x-2 mb-4" role="radiogroup" aria-label="Select account type">
            {(["rider", "driver", "admin"] as const).map((role) => (
              <button
                key={role}
                type="button"
                onClick={() => setValue("role", role as "rider" | "driver" | "admin", { shouldValidate: true })}
                className={`flex-1 px-4 py-2 rounded-[10px] text-sm font-medium transition ${
                  errors.role?.message ? "border-2 border-danger-light" : ""
                }`}
              >
                {role.charAt(0).toUpperCase() + role.slice(1)}
              </button>
            ))}
          </div>

          <Input
            {...register("phone")}
            label="Phone Number"
            placeholder="08012345678"
            type="tel"
            leftIcon={<Phone size={20} weight="bold" />}
            error={errors.phone?.message}
            autoComplete="tel"
          />

          <Input
            {...register("password")}
            label={errors.password ? "Enter OTP" : "OTP Code"}
            placeholder="Enter 6-digit code"
            type={showPassword ? "text" : "password"}
            leftIcon={<Lock size={20} weight="bold" />}
            rightIcon={
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="text-muted-light dark:text-muted-dark"
                aria-label={showPassword ? "Hide OTP" : "Show OTP"}
              >
                {showPassword ? <EyeSlash size={20} weight="bold" /> : <Eye size={20} weight="bold" />}
              </button>
            }
            error={errors.password?.message}
            autoComplete="one-time-code"
            inputMode="numeric"
          />

          {error && (
            <div className="p-3 rounded-[10px] bg-danger-light/10 text-danger-light dark:bg-danger-dark/10 dark:text-danger-dark text-sm" role="alert">
              {error}
            </div>
          )}

          <div className="flex items-center justify-between">
            <Link href="/auth/forgot-password" className="text-sm text-accent-light dark:text-accent-dark hover:underline">
              Need help signing in?
            </Link>
            <button
              type="button"
              onClick={() => requestOTP({ phone: watch("phone") || "", password: "", role: watch("role") || "rider" })}
              disabled={loading}
              className="text-sm text-accent-light dark:text-accent-dark hover:underline disabled:opacity-50"
            >
              {loading ? "Sending..." : "Send OTP"}
            </button>
          </div>

          <Button type="submit" className="w-full" size="lg" loading={loading}>
            Sign In
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-muted-light dark:text-muted-dark">
          Don&apos;t have an account?{" "}
          <Link href={`/auth/register?redirect=${encodeURIComponent(redirect)}`} className="text-accent-light dark:text-accent-dark font-medium hover:underline">
            Sign up
          </Link>
        </p>
      </div>
    </div>
  );
}