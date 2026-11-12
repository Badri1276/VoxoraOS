import { Icon } from "@/components/Icon";

export function ActivityPanel() {
  return (
    <section className="activity-panel" aria-labelledby="activity-title">
      <div className="activity-heading">
        <div><h2 id="activity-title">Recent activity</h2><p>Keep up with what’s happening across your workspace.</p></div>
        <button className="button button-secondary" type="button" disabled>View all activity</button>
      </div>
      <div className="empty-activity">
        <span className="empty-icon"><Icon name="activity" /></span>
        <strong>Your activity will show up here</strong>
        <span>Once your first voice employee is live, you’ll see their conversations here.</span>
      </div>
    </section>
  );
}
