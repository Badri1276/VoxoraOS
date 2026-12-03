"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { EmployeeDetails } from "@/components/EmployeeDetails";

export default function EmployeeDetailsPage() {
  const params = useParams<{ employeeId: string }>();
  const employeeId = Number(params.employeeId);

  return (
    <AppShell>
      <EmployeeDetails employeeId={employeeId} />
    </AppShell>
  );
}
