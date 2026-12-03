"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { LeadDetailWorkspace } from "@/components/LeadDetailWorkspace";

export default function LeadDetailsPage() {
  const params = useParams<{ leadId: string }>();
  return <AppShell><LeadDetailWorkspace leadId={Number(params.leadId)} /></AppShell>;
}
