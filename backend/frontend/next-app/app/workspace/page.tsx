import { AppShell } from "@/components/AppShell";
import { ActivityPanel } from "@/components/ActivityPanel";
import { FeatureGrid } from "@/components/FeatureGrid";
import { OnboardingBanner } from "@/components/OnboardingBanner";
import { EmployeeOverview } from "@/components/EmployeeOverview";
import Link from "next/link";

export default function WorkspacePage() {
  return (
    <AppShell>
      <div className="page-content">
        <section className="welcome-row">
          <div>
            <div className="eyebrow"><span className="eyebrow-dot" />YOUR AI WORKSPACE</div>
            <h1>Welcome to VoxoraOS <span className="wave">✦</span></h1>
            <p className="welcome-subtitle">Your outbound voice team starts here. Set up an AI employee to follow up with your business enquiries.</p>
          </div>
          <Link className="button button-primary" href="/employees/new">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
            Create voice employee
          </Link>
        </section>

        <OnboardingBanner />

        <section className="section-heading">
          <div><h2>Your workspace</h2><p>Manage outbound voice employees, leads, calls, and workflows.</p></div>
          <span className="subtle-link">Workspace tools</span>
        </section>

        <FeatureGrid />
        <EmployeeOverview />
        <ActivityPanel />

        <footer className="page-footer">
          <span>VoxoraOS <span className="footer-dot">·</span> Your AI sales team, ready to follow up.</span>
          <span>Made for people, powered by AI <span className="footer-spark">✦</span></span>
        </footer>
      </div>
    </AppShell>
  );
}
