import React from "react";
import { AuthCard } from "@/components/auth/AuthCard";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata = {
  title: "Login - RootGuard Enterprise",
  description: "Sign in to your RootGuard Enterprise account",
};

export default function LoginPage() {
  return (
    <AuthCard
      title="Welcome Back"
      subtitle="Sign in to access your RootGuard Enterprise incident intelligence platform"
    >
      <LoginForm />
    </AuthCard>
  );
}
