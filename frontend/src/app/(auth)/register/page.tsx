import React from "react";
import { AuthCard } from "@/components/auth/AuthCard";
import { RegisterForm } from "@/components/auth/RegisterForm";

export const metadata = {
  title: "Register - RootGuard Enterprise",
  description: "Create an account for RootGuard Enterprise platform",
};

export default function RegisterPage() {
  return (
    <AuthCard
      title="Create Account"
      subtitle="Join RootGuard Enterprise to monitor, detect, and remediate incidents autonomously"
    >
      <RegisterForm />
    </AuthCard>
  );
}
