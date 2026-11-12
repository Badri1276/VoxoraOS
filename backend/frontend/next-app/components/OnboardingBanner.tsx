export function OnboardingBanner() {
  return (
    <section className="setup-banner" aria-label="Getting started">
      <div className="banner-art" aria-hidden="true"><span className="orbit orbit-one" /><span className="orbit orbit-two" /><span className="banner-core"><svg viewBox="0 0 32 32"><path d="M7 11v10M12 7v18M17 12v8M22 5v22M27 11v10" /></svg></span></div>
      <div className="banner-copy">
        <div className="banner-kicker">A GREAT PLACE TO BEGIN</div>
        <h2>Meet your first voice employee</h2>
        <p>Give your AI employee a role, share what they need to know, and let them handle the conversations that matter.</p>
        <span className="text-button is-unavailable">Start with the basics <span>→</span></span>
      </div>
      <ol className="banner-steps" aria-label="Setup steps">
        <li className="step is-current"><span>1</span><div><strong>Choose a role</strong><small>Tell us what they’ll do</small></div></li>
        <li className="step"><span>2</span><div><strong>Share your knowledge</strong><small>Add your business details</small></div></li>
        <li className="step"><span>3</span><div><strong>Ready for a call</strong><small>Review and go live</small></div></li>
      </ol>
    </section>
  );
}
