import { NavLink, Outlet } from "react-router-dom";
import { useState } from "react";
import type { MouseEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import { confirmNavigation } from "../navGuard";

const QUOTATIONS_OPEN_KEY = "nav.quotationsOpen";

function readQuotationsOpen(): boolean {
  try {
    return localStorage.getItem(QUOTATIONS_OPEN_KEY) !== "false";
  } catch {
    return true;
  }
}

export default function Layout() {
  const { logout } = useAuth();
  const [quotationsOpen, setQuotationsOpen] = useState(readQuotationsOpen);

  function guardedNav(e: MouseEvent) {
    if (!confirmNavigation()) e.preventDefault();
  }

  function toggleQuotations() {
    const next = !quotationsOpen;
    setQuotationsOpen(next);
    try {
      localStorage.setItem(QUOTATIONS_OPEN_KEY, String(next));
    } catch {
      // storage unavailable: keep the in-memory state only
    }
  }

  return (
    <div className="app-shell">
      <nav className="sidebar">
        <div className="brand">Viziwall Quotes</div>
        <div className="nav-group">
          <div className="nav-title-row">
            <NavLink to="/" end onClick={guardedNav} className="nav-title">Quotations</NavLink>
            <button
              type="button"
              className="nav-toggle"
              aria-expanded={quotationsOpen}
              aria-controls="nav-quotations-sub"
              aria-label={quotationsOpen ? "Collapse Quotations" : "Expand Quotations"}
              onClick={toggleQuotations}
            >
              {quotationsOpen ? "▾" : "▸"}
            </button>
          </div>
          {quotationsOpen && (
            <div className="nav-sub" id="nav-quotations-sub">
              <NavLink to="/products" onClick={guardedNav}>Products</NavLink>
              <NavLink to="/events" onClick={guardedNav}>Events</NavLink>
              <NavLink to="/terms" onClick={guardedNav}>Terms &amp; Conditions</NavLink>
              <NavLink to="/not-included" onClick={guardedNav}>Not Included Items &amp; Services</NavLink>
            </div>
          )}
        </div>
        <NavLink to="/projects" onClick={guardedNav}>Approved Projects</NavLink>
        <NavLink to="/schedule" onClick={guardedNav}>Schedule</NavLink>
        <NavLink to="/customers" onClick={guardedNav}>Customers</NavLink>
        <div className="sidebar-spacer" />
        <NavLink to="/archive" onClick={guardedNav}>Archive</NavLink>
        <NavLink to="/backup" onClick={guardedNav}>Backup</NavLink>
        <button className="logout-btn" onClick={logout}>Log out</button>
      </nav>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
