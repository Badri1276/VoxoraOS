"use client";

import { useEmployees } from "@/components/EmployeeProvider";
import { Icon } from "@/components/Icon";
import Link from "next/link";

export function EmployeeOverview() {
  const { employees, status, error, reload } = useEmployees();

  return (
    <section className="activity-panel employee-panel" id="employees" aria-labelledby="employees-title">
      <div className="activity-heading">
        <div>
          <h2 id="employees-title">Voice employees</h2>
          <p>Employee configurations saved in your workspace.</p>
        </div>
        <span className="nav-count" aria-label={
          status === "success" ? `${employees.length} employees` : "Employee count unavailable"
        }>
          {status === "success" ? employees.length : status === "loading" ? "…" : "—"}
        </span>
      </div>

      {status === "loading" && (
        <div className="employee-feedback" role="status">
          <span className="employee-spinner" aria-hidden="true" />
          <span>Loading voice employees…</span>
        </div>
      )}

      {status === "error" && (
        <div className="employee-feedback employee-error" role="alert">
          <div>
            <strong>Couldn’t load voice employees</strong>
            <p>{error}</p>
          </div>
          <button className="button button-secondary" type="button" onClick={reload}>
            Try again
          </button>
        </div>
      )}

      {status === "success" && employees.length === 0 && (
        <div className="empty-activity">
          <span className="empty-icon"><Icon name="voice" /></span>
          <strong>No voice employees yet</strong>
          <span>Saved employee configurations will appear here.</span>
        </div>
      )}

      {status === "success" && employees.length > 0 && (
        <ul className="employee-list">
          {employees.map((employee) => (
            <li className="employee-card" key={employee.id}>
              <div className="employee-card-heading">
                <div>
                  <h3>{employee.name}</h3>
                  <p>{employee.role}</p>
                </div>
                <span className="employee-saved">Saved</span>
              </div>
              <p className="employee-instructions">{employee.instructions}</p>
              <div className="employee-details">
                <span>{employee.language}</span>
                <span>{employee.voice}</span>
                <span>{employee.code_mixing ? "Code mixing on" : "Code mixing off"}</span>
              </div>
              <Link className="button button-secondary" href={`/employees/${employee.id}/call`}>
                Start a voice session
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
