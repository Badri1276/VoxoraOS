import { Icon, type IconName } from "@/components/Icon";
import { useEmployees } from "@/components/EmployeeProvider";
import Link from "next/link";
import { usePathname } from "next/navigation";

type SidebarProps = { open: boolean; onClose: () => void };
const workspaceItems: { label: string; icon: IconName; active?: boolean }[] = [
  { label: "Overview", icon: "overview", active: true },
  { label: "Voice employees", icon: "voice" },
  { label: "Call activity", icon: "activity" },
  { label: "Leads", icon: "leads" },
  { label: "Knowledge base", icon: "knowledge" },
  { label: "Workflow automation", icon: "workflows" },
];

export function Sidebar({ open, onClose }: SidebarProps) {
  const { employees, status } = useEmployees();
  const pathname = usePathname();

  return (
    <>
      <aside className={`sidebar${open ? " is-open" : ""}`} aria-label="Main navigation">
        <Link className="brand" href="/workspace" aria-label="VoxoraOS workspace" onClick={onClose}>
          <span className="brand-mark"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M7 10v12M12 6v20M17 11v10M22 4v24M27 12v8" /></svg></span>
          <span className="brand-name">voxora<span>OS</span></span>
        </Link>
        <div className="workspace-switcher"><div className="workspace-avatar">V</div><div className="workspace-copy"><strong>Your workspace</strong><span>VoxoraOS workspace</span></div><span className="icon-button workspace-more" aria-hidden="true"><Icon name="more" /></span></div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {workspaceItems.map((item) => item.label === "Overview" ? (
            <Link className={`nav-item${pathname === "/workspace" ? " is-active" : ""}`} href="/workspace" aria-current={pathname === "/workspace" ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></Link>
          ) : item.label === "Voice employees" ? (
            <Link className={`nav-item${pathname.startsWith("/employees") ? " is-active" : ""}`} href="/employees" aria-current={pathname.startsWith("/employees") ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span><span className="nav-count">{status === "success" ? employees.length : status === "loading" ? "…" : "—"}</span></Link>
          ) : item.label === "Call activity" ? (
            <Link className={`nav-item${pathname.startsWith("/calls") ? " is-active" : ""}`} href="/calls" aria-current={pathname.startsWith("/calls") ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></Link>
          ) : item.label === "Leads" ? (
            <Link className={`nav-item${pathname.startsWith("/leads") ? " is-active" : ""}`} href="/leads" aria-current={pathname.startsWith("/leads") ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></Link>
          ) : item.label === "Workflow automation" ? (
            <Link className={`nav-item${pathname.startsWith("/workflows") ? " is-active" : ""}`} href="/workflows" aria-current={pathname.startsWith("/workflows") ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></Link>
          ) : item.label === "Knowledge base" ? (
            <Link className={`nav-item${pathname.startsWith("/knowledge") ? " is-active" : ""}`} href="/knowledge" aria-current={pathname.startsWith("/knowledge") ? "page" : undefined} key={item.label} onClick={onClose}><Icon name={item.icon} /><span>{item.label}</span></Link>
          ) : (
            <button className="nav-item" type="button" disabled aria-disabled="true" key={item.label} title={`${item.label} is not available yet`}><Icon name={item.icon} /><span>{item.label}</span>{item.label === "Voice employees" && <span className="nav-count">{status === "success" ? employees.length : status === "loading" ? "…" : "—"}</span>}</button>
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
