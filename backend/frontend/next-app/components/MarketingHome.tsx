import Link from "next/link";
import type { ReactNode } from "react";
import styles from "./MarketingHome.module.css";

const offerings = [
  {
    number: "01",
    title: "Instant AI Lead Follow-up",
    description: "Call new website enquiries after they explicitly request a callback. The current VoxoraOS flow validates consent and the destination before dispatch.",
    status: "Available for a controlled demo",
    available: true,
  },
  {
    number: "02",
    title: "Bulk AI Calling Campaigns",
    description: "Upload eligible contact lists and manage outbound campaigns with consent, suppression, and pacing controls.",
    status: "Planned — not available yet",
    available: false,
  },
  {
    number: "03",
    title: "Google Sheets Auto-Calling",
    description: "Start a follow-up when an eligible lead is added to a connected spreadsheet.",
    status: "Planned — not available yet",
    available: false,
  },
  {
    number: "04",
    title: "Scheduled Follow-up Automation",
    description: "Arrange future outbound follow-ups at times agreed with the prospect.",
    status: "Planned — not available yet",
    available: false,
  },
  {
    number: "05",
    title: "AI Lead Qualification",
    description: "Understand a prospect’s requirements, budget, interest, and purchase intent during an outbound conversation.",
    status: "Planned — not available yet",
    available: false,
  },
  {
    number: "06",
    title: "Order Confirmation & Customer Reminder Calls",
    description: "Place scheduled outbound calls to confirm orders and remind customers about important next steps.",
    status: "Planned — not available yet",
    available: false,
  },
];

const industries = [
  { title: "Real estate", detail: "Respond to property enquiries and arrange a human follow-up." },
  { title: "Education", detail: "Follow up on course and admissions enquiries." },
  { title: "Local services", detail: "Call back people who request an estimate or consultation." },
  { title: "Automotive", detail: "Follow up on vehicle, service, and test-drive enquiries." },
];

const navItems = [
  ["Home", "#home"],
  ["Outbound Solutions", "#solutions"],
  ["Industries", "#industries"],
  ["How It Works", "#how-it-works"],
  ["Pricing", "#pricing"],
] as const;

function Brand() {
  return (
    <Link className={styles.brand} href="/" aria-label="VoxoraOS home">
      <span className={styles.brandMark} aria-hidden="true">
        <svg viewBox="0 0 32 32"><path d="M7 10v12M12 6v20M17 11v10M22 4v24M27 12v8" /></svg>
      </span>
      <span className={styles.brandName}>voxora<span>OS</span></span>
    </Link>
  );
}

function DemoLink({ className, children }: { className: string; children: ReactNode }) {
  return <Link className={className} href="/request-call">{children}</Link>;
}

export function MarketingHome() {
  return (
    <div className={styles.site}>
      <a className={styles.skipLink} href="#main-content">Skip to content</a>
      <header className={styles.header}>
        <Brand />
        <nav className={styles.desktopNav} aria-label="Main navigation">
          {navItems.map(([label, href]) => <a href={href} key={label}>{label}</a>)}
        </nav>
        <div className={styles.headerActions}>
          <Link className={styles.workspaceLink} href="/workspace">Workspace</Link>
          <DemoLink className={styles.headerCta}>Book a Demo <span aria-hidden="true">↗</span></DemoLink>
        </div>
        <details className={styles.mobileNav}>
          <summary aria-label="Open navigation menu">Menu <span aria-hidden="true">☰</span></summary>
          <nav aria-label="Mobile navigation">
            {navItems.map(([label, href]) => <a href={href} key={label}>{label}</a>)}
            <Link href="/workspace">Workspace</Link>
            <DemoLink className={styles.mobileCta}>Book a Demo</DemoLink>
          </nav>
        </details>
      </header>

      <main id="main-content">
        <section className={styles.hero} id="home">
          <div className={styles.heroCopy}>
            <div className={styles.eyebrow}><span />OUTBOUND AI CALLING FOR SALES TEAMS</div>
            <h1>VoxoraOS — Your AI Sales Team. <em>Always Ready to Call.</em></h1>
            <p className={styles.heroDescription}>
              Follow up with new website enquiries through consent-based outbound calls from an AI voice employee.
            </p>
            <p className={styles.availabilityNote}>
              Today, the working flow is consented website lead follow-up. Other services below are clearly marked as planned until they are ready.
            </p>
            <div className={styles.heroActions}>
              <DemoLink className={styles.primaryButton}>Book a Demo <span aria-hidden="true">↗</span></DemoLink>
              <a className={styles.secondaryButton} href="#solutions">Explore Outbound Solutions <span aria-hidden="true">↓</span></a>
            </div>
            <div className={styles.heroFootnote}>A callback is placed only after explicit consent and backend authorization.</div>
          </div>

          <div className={styles.heroVisual} aria-label="Outbound lead follow-up flow">
            <div className={styles.visualTopline}><span className={styles.liveDot} />CURRENT WORKING FLOW</div>
            <div className={styles.callCard}>
              <div className={styles.callCardHeader}>
                <span className={styles.callAvatar}>V</span>
                <span><strong>VoxoraOS voice employee</strong><small>Consented lead follow-up</small></span>
                <span className={styles.callTag}>OUTBOUND</span>
              </div>
              <div className={styles.waveform} aria-hidden="true"><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /></div>
              <div className={styles.callFlow}>
                <div><span>1</span><p><strong>Enquiry submitted</strong><small>Website form</small></p><b>✓</b></div>
                <div><span>2</span><p><strong>Consent checked</strong><small>Required before calling</small></p><b>✓</b></div>
                <div><span>3</span><p><strong>AI follow-up call</strong><small>Authorized outbound route</small></p><b className={styles.flowArrow}>→</b></div>
              </div>
              <div className={styles.callCardFooter}><span>One request · one idempotent call job</span><span className={styles.secureMark}>Protected</span></div>
            </div>
            <div className={styles.visualCaption}>Designed to respond while an enquiry is still fresh.</div>
          </div>
        </section>

        <section className={styles.outcomeBand} aria-label="Customer outcome">
          <span className={styles.outcomeMark} aria-hidden="true">↗</span>
          <p>Never lose another customer enquiry because nobody followed up.</p>
          <span className={styles.outcomeLabel}>THE OUTBOUND PROMISE</span>
        </section>

        <section className={styles.section} id="solutions">
          <div className={styles.sectionHeading}>
            <div><span className={styles.sectionEyebrow}>OUTBOUND SOLUTIONS</span><h2>Make every follow-up count.</h2></div>
            <p>Start with consented website lead callbacks. More outbound workflows will be introduced as they are built and verified.</p>
          </div>
          <div className={styles.offerGrid}>
            {offerings.map((offer) => (
              <article className={`${styles.offerCard} ${offer.available ? styles.offerAvailable : ""}`} key={offer.number}>
                <div className={styles.offerTop}><span className={styles.offerNumber}>{offer.number}</span><span className={`${styles.status} ${offer.available ? styles.statusAvailable : styles.statusPlanned}`}>{offer.status}</span></div>
                <h3>{offer.title}</h3>
                <p>{offer.description}</p>
                {offer.available && <DemoLink className={styles.offerLink}>See the current flow <span aria-hidden="true">→</span></DemoLink>}
              </article>
            ))}
          </div>
        </section>

        <section className={styles.industriesSection} id="industries">
          <div className={styles.sectionHeading}>
            <div><span className={styles.sectionEyebrow}>INDUSTRIES & USE CASES</span><h2>Built around the moment a lead reaches out.</h2></div>
            <p>These are example outbound use cases, not claims about current customers or deployed industry-specific products.</p>
          </div>
          <div className={styles.industryGrid}>
            {industries.map((industry, index) => <article className={styles.industryCard} key={industry.title}><span>0{index + 1}</span><h3>{industry.title}</h3><p>{industry.detail}</p></article>)}
          </div>
        </section>

        <section className={styles.section} id="how-it-works">
          <div className={styles.sectionHeading}>
            <div><span className={styles.sectionEyebrow}>HOW IT WORKS</span><h2>A clear path from enquiry to follow-up.</h2></div>
            <p>The current form flow includes a stable submission ID, explicit consent, validation, authorization, and one dispatch job.</p>
          </div>
          <ol className={styles.steps}>
            <li><span>01</span><h3>A customer sends an enquiry</h3><p>The website form captures their number and request.</p></li>
            <li><span>02</span><h3>They choose whether to be called</h3><p>VoxoraOS checks the submission, consent, and call eligibility.</p></li>
            <li><span>03</span><h3>The AI employee follows up</h3><p>An authorized request is sent through the existing voice-call route and its status is saved.</p></li>
          </ol>
        </section>

        <section className={styles.pricingSection} id="pricing">
          <div><span className={styles.sectionEyebrow}>PRICING</span><h2>Talk with us about an outbound pilot.</h2><p>Pricing details are not published on this site. Request a demo to discuss current availability and fit.</p></div>
          <DemoLink className={styles.lightButton}>Book a Demo <span aria-hidden="true">↗</span></DemoLink>
        </section>

        <section className={styles.demoSection} id="demo">
          <span className={styles.sectionEyebrow}>START WITH OUTBOUND</span>
          <h2>Ready to follow up while interest is high?</h2>
          <p>Request a callback and choose whether VoxoraOS may contact you. The form records your choice before any call can be authorized.</p>
          <DemoLink className={styles.primaryButton}>Book a Demo <span aria-hidden="true">↗</span></DemoLink>
        </section>
      </main>

      <footer className={styles.footer}>
        <Brand />
        <span>Outbound AI calling, with consent at the center.</span>
        <nav aria-label="Footer navigation"><a href="#solutions">Solutions</a><a href="#how-it-works">How it works</a><Link href="/workspace">Workspace</Link><Link href="/request-call">Book a Demo</Link></nav>
        <small>© {new Date().getFullYear()} VoxoraOS</small>
      </footer>
    </div>
  );
}
