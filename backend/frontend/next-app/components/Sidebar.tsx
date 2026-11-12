import { Icon, type IconName } from "@/components/Icon";

type SidebarProps = { open: boolean; onClose: () => void };
const workspaceItems: { label: string; icon: IconName; active?: boolean; count?: string }[] = [
  { label: "Overview", icon: "overview", active: true },
  { label: "Voice employees", icon: "voice", count: "0" },
  { label: "Call activity", icon: "activity" },
  { label: "Knowledge base", icon: "knowledge" },
];

export function Sidebar({ open, onClose }: SidebarProps) {
  return (
    <>
      <aside className={`sidebar${open ? " is-open" : ""}`} aria-label="Main navigation">
        <a className="brand" href="#home" aria-label="VoxoraOS home" onClick={onClose}>
          <span className="brand-mark"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M7 10v12M12 6v20M17 11v10M22 4v24M27 12v8" /></svg></span>
          <span className="brand-name">voxora<span>OS</span></span>
        </a>
        <div className="workspace-switcher"><div className="workspace-avatar">V</div><div className="workspace-copy"><strong>Your workspace</strong><span>VoxoraOS workspace</span></div><span className="icon-button workspace-more" aria-hidden="true"><Icon name="more" /></span></div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {workspaceItems.map((item) => item.active ? (
            <a className="nav-item is-active" href="#home" aria-current="page" key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></a>
          ) : (
            <button className="nav-item" type="button" disabled aria-disabled="true" key={item.label} title={`${item.label} is not available yet`}><Icon name={item.icon} /><span>{item.label}</span>{item.count && <span className="nav-count">{item.count}</span>}</button>
          ))}
        </nav>
        <div className="nav-label nav-label-lower">PREFERENCES</div>
        <nav className="nav-list"><button className="nav-item" type="button" disabled aria-disabled="true" title="Settings are not available yet"><Icon name="settings" /><span>Settings</span></button></nav>
        <div className="sidebar-bottom">
          <div className="help-card"><div className="help-icon"><Icon name="help" /></div><strong>Need a hand?</strong><span>We’re here to help you get started.</span><a href="mailto:support@voxoraos.com">Contact support <span>↗</span></a></div>
          <div className="profile-row"><span className="profile-avatar">YO</span><span className="profile-copy"><strong>Your profile</strong><small>Workspace owner</small></span><Icon className="profile-chevron" name="chevron" /></div>
        </div>
      </aside>
      <button className={`mobile-scrim${open ? " is-visible" : ""}`} aria-label="Close navigation" onClick={onClose} tabIndex={open ? 0 : -1} />
    </>
  );
}
