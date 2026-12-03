"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { CallDetailWorkspace } from "@/components/CallDetailWorkspace";

export default function CallDetailsPage() {
  const params = useParams<{ callId: string }>();
  return <AppShell><CallDetailWorkspace callId={params.callId} /></AppShell>;
}
