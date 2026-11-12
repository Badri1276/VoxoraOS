import { Icon } from "@/components/Icon";

const features = [
  { className: "feature-violet", icon: "voice" as const, title: "Voice employees", description: "Create helpful AI teammates for calls, questions, and follow-ups.", footer: "Get your first employee ready" },
  { className: "feature-blue", icon: "knowledge" as const, title: "Business knowledge", description: "Keep your business details in one place for your team to use.", footer: "Add your first resource" },
  { className: "feature-amber", icon: "activity" as const, title: "Call activity", description: "See conversations and follow what your AI employees are handling.", footer: "Your activity will appear here" },
];

export function FeatureGrid() {
  return (
    <section className="feature-grid" aria-label="Workspace features">
      {features.map((feature) => (
        <article className={`feature-card ${feature.className}`} key={feature.title}>
          <div className="feature-top"><span className="feature-icon"><Icon name={feature.icon} /></span><span className="feature-arrow" aria-hidden="true">↗</span></div>
          <h3>{feature.title}</h3>
          <p>{feature.description}</p>
          <span className="feature-foot">{feature.footer}<b aria-hidden="true">→</b></span>
        </article>
      ))}
    </section>
  );
}
