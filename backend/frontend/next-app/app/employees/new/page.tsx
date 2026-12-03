import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { CreateEmployeeForm } from "@/components/CreateEmployeeForm";

export default function NewEmployeePage() {
  return (
    <AppShell>
      <div className="page-content employee-builder-page">
        <Link className="back-link" href="/">
          <span aria-hidden="true">←</span> Back to overview
        </Link>
        <div className="builder-heading">
          <div>
            <div className="eyebrow"><span className="eyebrow-dot" />YOUR AI WORKSPACE</div>
            <h1>Create a voice employee</h1>
            <p className="welcome-subtitle">Set up a helpful AI teammate for the conversations your business handles every day.</p>
          </div>
          <span className="builder-step-label">EMPLOYEE SETUP <b>•</b> 1 OF 1</span>
        </div>
        <CreateEmployeeForm />
      </div>
    </AppShell>
  );
}
