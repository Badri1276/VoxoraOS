"use client";

import Link from "next/link";
import { useEmployees } from "@/components/EmployeeProvider";

export function OnboardingBanner() {
  const { employees, status } = useEmployees();
  const hasEmployees = status === "success" && employees.length > 0;
  const hasNoEmployees = status === "success" && employees.length === 0;
  const title = hasEmployees
    ? "Your AI voice team is growing."
    : hasNoEmployees
      ? "Meet your first voice employee."
      : status === "error"
        ? "Your voice team is temporarily unavailable."
        : "Checking your voice team…";
  const description = hasEmployees
    ? "Add another helpful AI teammate with a role, language, and guidance tailored to your business."
    : hasNoEmployees
      ? "Give your AI employee a role, share what they need to know, and let them handle the conversations that matter."
      : status === "error"
        ? "We could not check your saved employees just now. You can still create an employee or try loading the list again below."
        : "Loading your saved employee configurations.";

  return (
    <section className="setup-banner" aria-label="Getting started">
      <div className="banner-art" aria-hidden="true">
        <span className="orbit orbit-one" />
        <span className="orbit orbit-two" />
        <span className="banner-core"><svg viewBox="0 0 32 32"><path d="M7 11v10M12 7v18M17 12v8M22 5v22M27 11v10" /></svg></span>
      </div>
      <div className="banner-copy">
        <div className="banner-kicker">A GREAT PLACE TO BEGIN</div>
        <h2>{title}</h2>
        <p>{description}</p>
        <Link className="text-button" href="/employees/new">
          {hasEmployees ? "Create another employee" : "Start with the basics"} <span aria-hidden="true">&rarr;</span>
        </Link>
      </div>
      <ol className="banner-steps" aria-label="Setup steps">
        <li className="step is-current"><span>1</span><div><strong>Choose a role</strong><small>Tell us what they&apos;ll do</small></div></li>
        <li className="step"><span>2</span><div><strong>Share your knowledge</strong><small>Add your business details</small></div></li>
        <li className="step"><span>3</span><div><strong>Ready for a call</strong><small>Review and go live</small></div></li>
      </ol>
    </section>
  );
}
