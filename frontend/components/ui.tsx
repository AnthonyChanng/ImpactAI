"use client";
import Link from "next/link";
import { ArrowLeft, ArrowRight, ArrowDownRight, Info, LoaderCircle, RefreshCw, X } from "lucide-react";
import type { Performance } from "@/types/api";
import { initials, number, ordinal } from "@/lib/format";

export function Heading({eyebrow, title, description, action}: {eyebrow: string; title: string; description: string; action?: React.ReactNode}) {
  return <div className="page-heading"><div><div className="eyebrow"><span/>{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}
export function Card({title, subtitle, action, children, className = ""}: {title?: string; subtitle?: string; action?: React.ReactNode; children: React.ReactNode; className?: string}) {
  return <section className={`card ${className}`}>{title && <div className="card-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>}{children}</section>;
}
export function Stat({label, value, sub, icon, accent}: {label: string; value: string; sub: string; icon?: React.ReactNode; accent?: boolean}) {
  return <div className={`stat-card ${accent ? "stat-accent" : ""}`}><div className="stat-top"><span>{label}</span>{icon}</div><strong>{value}</strong><small>{sub}</small></div>;
}
export function State({loading, error, retry, empty}: {loading?: boolean; error?: string; retry?: () => void; empty?: boolean}) {
  if (error) return <div className="state-panel" role="alert"><Info size={24}/><h2>Data is unavailable</h2><p>{error}</p>{retry && <button className="button secondary" onClick={retry}><RefreshCw size={14}/> Retry</button>}</div>;
  if (loading) return <div className="state-panel" role="status"><LoaderCircle className="spin" size={24}/><p>Loading historical analysis…</p></div>;
  if (empty) return <div className="state-panel"><h2>No results found</h2><p>Try a different search or fewer filters.</p></div>;
  return null;
}
export function Note({children}: {children: React.ReactNode}) { return <div className="note"><Info size={16}/><div>{children}</div></div>; }
export function ClearFilters({onClick}: {onClick: () => void}) {
  return <button type="button" className="clear-filters" onClick={onClick}><X size={15} aria-hidden="true"/> Clear filters</button>;
}
export function Pagination({page, total, size = 20, setPage, disabled = false}: {page: number; total: number; size?: number; disabled?: boolean; setPage: (page: number) => void}) {
  const lastPage = Math.max(1, Math.ceil(total / size));
  return <div className="pagination"><span>{number(total)} results · Page {page} of {lastPage}</span><div><button type="button" className="button secondary" disabled={disabled || page === 1} onClick={() => setPage(Math.min(page - 1, lastPage))}><ArrowLeft size={14}/> Previous</button><button type="button" className="button secondary" disabled={disabled || page * size >= total} onClick={() => setPage(page + 1)}>Next <ArrowRight size={14}/></button></div></div>;
}
export function Scoreboard({players, selected, onInspect}: {players: Performance[]; selected?: number; onInspect: (id: number) => void}) {
  return <div className="table-scroll"><table>
    <thead><tr><th>Player / Agent</th><th>K / D / A</th><th>ACS</th><th>ADR</th><th>FK / FD</th><th>Index <span title="Equal-weight heuristic contextual score">ⓘ</span></th><th>Peer percentile</th></tr></thead>
    <tbody>{players.map(p => <tr className={p.player_id === selected ? "selected-row" : ""} key={p.player_id}>
      <td><div className="scoreboard-person">
        <Link className="identity" href={`/players/${p.player_id}?game=${p.game.id}`}>
          <span className={`agent-avatar agent-${p.agent}`}>{initials(p.agent)}</span>
          <span><strong>{p.player_name}</strong><small>{p.agent}</small></span>
        </Link>
        <button type="button" className="inspect-player" aria-label={`Inspect ${p.player_name} in this match`} onClick={() => onInspect(p.player_id)}>Inspect <ArrowDownRight size={13}/></button>
      </div></td>
      <td className="mono nowrap">{p.kills} / {p.deaths} / {p.assists}</td><td>{number(p.acs)}</td><td>{number(p.adr)}</td><td className="mono">{number(p.first_kills)} / {number(p.first_deaths)}</td>
      <td><span className={`score-chip ${p.impact.score >= 50 ? "positive" : "negative"}`}>{number(p.impact.score, 1)}</span></td>
      <td><div className="percentile-cell"><div><span style={{width: `${p.impact.percentile}%`}}/></div><span>{ordinal(p.impact.percentile)}</span></div></td>
    </tr>)}</tbody>
  </table></div>;
}
