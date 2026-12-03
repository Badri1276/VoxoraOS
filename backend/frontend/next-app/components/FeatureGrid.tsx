import { Icon } from "@/components/Icon";
import Link from "next/link";

const features = [
  { href: "/employees/new", className: "feature-violet", icon: "voice" as const, title: "Voice employees", description: "Create helpful AI teammates for calls, questions, and follow-ups.", footer: "Get your first employee ready" },
  { href: "/knowledge", className: "feature-blue", icon: "knowledge" as const, title: "Business knowledge", description: "Keep your business details in one place for your team to use.", footer: "Add your first resource" },
  { href: "/calls", className: "feature-amber", icon: "activity" as const, title: "Call activity", description: "See conversations and follow what your AI employees are handling.", footer: "Review recent calls" },
];

export function FeatureGrid() {
  return (
    <section className="feature-grid" aria-label="Workspace features">
      {features.map((feature) => (
        <Link href={feature.href} className={`feature-card ${feature.className}`} key={feature.title}>
          <div className="feature-top"><span className="feature-icon"><Icon name={feature.icon} /></span><span className="feature-arrow" aria-hidden="true">↗</span></div>
          <h3>{feature.title}</h3>
          <p>{feature.description}</p>
          <span className="feature-foot">{feature.footer}<b aria-hidden="true">→</b></span>
        </Link>
      ))}
    </section>
  );
}
