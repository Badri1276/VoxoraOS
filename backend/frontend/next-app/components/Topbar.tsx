import { Icon } from "@/components/Icon";

type TopbarProps = { theme: "light" | "dark"; onToggleTheme: () => void; onOpenMenu: () => void };

export function Topbar({ theme, onToggleTheme, onOpenMenu }: TopbarProps) {
  return (
    <header className="topbar">
      <button className="icon-button menu-toggle" type="button" aria-label="Open navigation" onClick={onOpenMenu}><Icon name="menu" /></button>
      <div className="breadcrumbs"><span>Workspace</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 18 6-6-6-6" /></svg><strong>Overview</strong></div>
      <div className="topbar-actions">
        <span className="status-pill"><span />Getting started</span>
        <button className="icon-button theme-toggle" type="button" aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} onClick={onToggleTheme}><Icon name={theme === "dark" ? "sun" : "moon"} /></button>
      </div>
    </header>
  );
}
