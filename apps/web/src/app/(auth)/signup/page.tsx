import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard } from "@/components/seshat/auth-card";

export const metadata: Metadata = { title: "Sign up · Seshat" };

export default function Page() {
  // Suspense: the card reads the query string (a sign-in error sent back by GitHub).
  return <Suspense><AuthCard mode="signup" /></Suspense>;
}
