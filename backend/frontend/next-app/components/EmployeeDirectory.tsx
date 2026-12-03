"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { useEmployees } from "@/components/EmployeeProvider";
import type { Employee } from "@/lib/api";

type ViewMode = "grid" | "list";

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      }).format(date);
}

function EmployeeCard({ employee, mode }: { employee: Employee; mode: ViewMode }) {
  return (
    <article className={`directory-card${mode === "list" ? " is-list" : ""}`}>
      <div className="directory-card-top">
        <span className="directory-avatar" aria-hidden="true">
          {employee.name.trim().slice(0, 1).toUpperCase() || "V"}
        </span>
        <div className="directory-card-title">
          <h2>{employee.name}</h2>
          <p>{employee.role}</p>
        </div>
        <span className="directory-employee-id">ID {employee.id}</span>
      </div>

      <p className="directory-instructions">{employee.instructions}</p>

      <dl className="directory-meta">
        <div><dt>Language</dt><dd>{employee.language}</dd></div>
        <div><dt>Voice</dt><dd>{employee.voice}</dd></div>
        <div><dt>Code mixing</dt><dd>{employee.code_mixing ? "On" : "Off"}</dd></div>
        <div><dt>Created</dt><dd>{formatDate(employee.created_at)}</dd></div>
      </dl>

      <div className="directory-card-actions">
        <Link className="button button-secondary" href={`/employees/${employee.id}`}>
          View details
        </Link>
        <Link className="button button-secondary" href={`/employees/${employee.id}?edit=1`}>
          Edit employee
        </Link>
        <Link className="button button-secondary" href={`/employees/${employee.id}/call`}>
          <Icon name="voice" /> Test employee
        </Link>
      </div>
    </article>
  );
}

export function EmployeeDirectory() {
  const { employees, status, error, reload } = useEmployees();
  const [search, setSearch] = useState("");
  const [role, setRole] = useState("all");
  const [language, setLanguage] = useState("all");
  const [view, setView] = useState<ViewMode>("grid");

  const roles = useMemo(
    () => [...new Set(employees.map((employee) => employee.role).filter(Boolean))].sort(),
    [employees],
  );
  const languages = useMemo(
    () => [...new Set(employees.map((employee) => employee.language).filter(Boolean))].sort(),
    [employees],
  );
  const filteredEmployees = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return employees.filter((employee) => {
      const matchesSearch = !query || [
        employee.name,
        employee.role,
        employee.instructions,
        employee.language,
        employee.voice,
      ].some((value) => value.toLocaleLowerCase().includes(query));
      return matchesSearch && (role === "all" || employee.role === role) &&
        (language === "all" || employee.language === language);
    });
  }, [employees, language, role, search]);

  const hasFilters = Boolean(search || role !== "all" || language !== "all");

  return (
    <div className="page-content employee-directory-page">
      <section className="directory-heading" aria-labelledby="directory-title">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" />YOUR AI WORKSPACE</div>
          <h1 id="directory-title">Voice Employees</h1>
          <p className="welcome-subtitle">Manage and monitor your AI voice workforce.</p>
        </div>
        <Link className="button button-primary" href="/employees/new">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
          Create Voice Employee
        </Link>
      </section>

      <section className="directory-toolbar" aria-label="Search and filter employees">
        <label className="directory-search">
          <span className="directory-search-icon" aria-hidden="true">⌕</span>
          <span className="sr-only">Search employees</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search employees"
          />
        </label>
        <label className="directory-filter">
          <span className="sr-only">Filter by role</span>
          <select value={role} onChange={(event) => setRole(event.target.value)}>
            <option value="all">All roles</option>
            {roles.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <label className="directory-filter">
          <span className="sr-only">Filter by language</span>
          <select value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="all">All languages</option>
            {languages.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <div className="directory-view-toggle" role="group" aria-label="Employee display mode">
          <button type="button" aria-pressed={view === "grid"} onClick={() => setView("grid")}>Grid</button>
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}>List</button>
        </div>
      </section>

      {status === "loading" && (
        <div className="employee-feedback" role="status">
          <span className="employee-spinner" aria-hidden="true" />
          <span>Loading voice employees…</span>
        </div>
      )}

      {status === "error" && (
        <div className="employee-feedback employee-error" role="alert">
          <div><strong>Couldn’t load voice employees</strong><p>{error}</p></div>
          <button className="button button-secondary" type="button" onClick={reload}>Try again</button>
        </div>
      )}

      {status === "success" && employees.length === 0 && (
        <section className="directory-empty" aria-labelledby="directory-empty-title">
          <span className="directory-empty-art" aria-hidden="true"><Icon name="voice" /></span>
          <p className="directory-empty-kicker">YOUR VOICE TEAM STARTS HERE</p>
          <h2 id="directory-empty-title">Create your first voice employee</h2>
          <p>Configure an AI teammate with its own role, instructions, language, and voice. Your saved employees will be ready to test from this workspace.</p>
          <Link className="button button-primary" href="/employees/new">Create Voice Employee</Link>
        </section>
      )}

      {status === "success" && employees.length > 0 && (
        <section className="directory-results" aria-label="Voice employees">
          <div className="directory-results-heading">
            <p>{filteredEmployees.length} {filteredEmployees.length === 1 ? "employee" : "employees"}</p>
            {hasFilters && <button type="button" className="directory-clear" onClick={() => { setSearch(""); setRole("all"); setLanguage("all"); }}>Clear filters</button>}
          </div>
          {filteredEmployees.length > 0 ? (
            <div className={`directory-grid${view === "list" ? " is-list" : ""}`}>
              {filteredEmployees.map((employee) => <EmployeeCard key={employee.id} employee={employee} mode={view} />)}
            </div>
          ) : (
            <div className="directory-no-results"><strong>No matching employees</strong><span>Try changing your search or filters.</span></div>
          )}
        </section>
      )}
    </div>
  );
}
