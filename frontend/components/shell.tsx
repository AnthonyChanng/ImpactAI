"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, ArrowUpRight, Bot, ChartNoAxesCombined, ChevronRight, CircleHelp, Crosshair, FlaskConical, LayoutDashboard, Menu, Swords, Users, X } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { hasSlowRequest, subscribeToSlowRequests } from "@/lib/api";

const links = [
  {href: "/", label: "Overview", icon: LayoutDashboard},
  {href: "/players", label: "Players", icon: Users},
  {href: "/matches", label: "Match analysis", icon: Swords},
  {href: "/agents", label: "Agent analytics", icon: Crosshair},
  {href: "/models", label: "Model insights", icon: FlaskConical},
  {href: "/coach", label: "AI Coach", icon: Bot},
];

function Navigation({current, close}: {current?: string; close?: () => void}) {
  return <>
    <div className="brand-row"><Link className="brand" aria-label="ImpactAI overview" href="/" onClick={close}>
      <span className="brand-mark"><Activity size={23} strokeWidth={2.5}/></span><span>impact<span className="brand-ai">ai</span></span>
    </Link>{close && <button type="button" className="icon-button" onClick={close} aria-label="Close navigation"><X size={20}/></button>}</div>
    <div className="workspace"><span className="workspace-icon"><Crosshair size={19}/></span><div>VALORANT<small>Professional esports</small></div></div>
    <nav aria-label="Main navigation">{links.map(({href, label, icon: Icon}) => <Link key={href} href={href} onClick={close} aria-current={href === current ? "page" : undefined} className={`nav-link${href === current ? " active" : ""}`}>
      <Icon size={18}/><span>{label}</span>{href === current && <ChevronRight className="nav-current" size={14}/>}
    </Link>)}</nav>
    <div className="sidebar-bottom"><div className="dataset-status"><span className="status-dot"/> VCT dataset<small>SEASONS 2021 — 2026</small></div>
      <Link className="method-link" href="/models" onClick={close}><CircleHelp size={16}/> Methodology &amp; limitations</Link></div>
  </>;
}

// One line for every page, shown while any API request has been waiting for several seconds.
// A hosted API that went to sleep needs about a minute to start; the request keeps waiting.
// It adds to the page's own loading state and goes away when the answer arrives.
function WakingNotice() {
  const slow = useSyncExternalStore(subscribeToSlowRequests, hasSlowRequest, () => false);
  if (!slow) return null;
  return <p className="waking-notice" role="status">The API is starting up. On the hosted demo this can take up to a minute; the page will finish loading by itself.</p>;
}

export function Shell({children}: {children: React.ReactNode}) {
  const path = usePathname();
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const current = links.find(link => link.href === "/" ? path === "/" : path.startsWith(link.href));
  function close() { dialog.current?.close(); }
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 761px)");
    function onResize() { if (desktop.matches) close(); }
    desktop.addEventListener("change", onResize);
    window.addEventListener("popstate", close);
    return () => { desktop.removeEventListener("change", onResize); window.removeEventListener("popstate", close); };
  }, []);
  return <div className="app-shell">
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar desktop-sidebar"><Navigation current={current?.href}/></aside>
    <dialog id="mobile-navigation" className="sidebar mobile-drawer" aria-label="Workspace navigation" ref={dialog} onClose={() => setOpen(false)} onClick={event => {if (event.target === event.currentTarget && event.clientX >= event.currentTarget.getBoundingClientRect().right) close();}}>
      <Navigation current={current?.href} close={close}/>
    </dialog>
    <div className="main-wrap"><header className="topbar"><div className="breadcrumb">
      <button className="mobile-toggle icon-button" type="button" aria-label="Open navigation" aria-controls="mobile-navigation" aria-expanded={open} onClick={() => {dialog.current?.showModal(); setOpen(true);}}><Menu size={20}/></button>
      <ChartNoAxesCombined size={16}/><span>Workspace</span><ChevronRight size={14}/><strong>{current?.label || "Analysis"}</strong>
    </div><Link href="/coach" className="header-coach"><Bot size={16}/> AI Coach <ArrowUpRight size={14}/></Link></header>
      <main id="main" tabIndex={-1}><WakingNotice/>{children}</main><footer><span>ImpactAI <span className="muted">/</span> Historical performance intelligence</span><p className="data-credit">Data from the Kaggle dataset <a href="https://www.kaggle.com/datasets/ryanluong1/valorant-champion-tour-2021-2023-data" target="_blank" rel="noopener noreferrer">Valorant Champion Tour 2021-2026 Data</a>, collected from VLR.gg. A non-commercial fan project, not affiliated with or endorsed by Riot Games or VLR.gg.</p></footer>
    </div>
  </div>;
}
