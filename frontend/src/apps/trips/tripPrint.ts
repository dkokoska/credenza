import type { TripDetailResponse, TripOverviewResponse } from "./types";

function esc(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

export function openPrintableTripBinder(
  detail: TripDetailResponse,
  overview: TripOverviewResponse | null
): void {
  const win = window.open("", "_blank", "width=960,height=780");
  if (!win) return;

  const { trip, items, expenses, packing } = detail;
  const days = Array.from(new Set(items.map((i) => i.day_number))).sort((a, b) => a - b);
  const spent = expenses.reduce((s, e) => s + e.amount_usd, 0);

  const html = `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>TripDesk Binder — ${esc(trip.name)}</title>
  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #0f172a; margin: 28px; line-height: 1.45; }
    h1 { font-size: 22px; margin: 0 0 4px; }
    h2 { font-size: 14px; text-transform: uppercase; letter-spacing: 0.06em; color: #0369a1; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; margin-top: 22px; }
    .meta { font-size: 12px; color: #475569; margin-bottom: 14px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
    th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #e2e8f0; }
    th { background: #f8fafc; font-weight: 600; }
    .code { font-family: ui-monospace, monospace; background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 11px; }
    @media print { body { margin: 14px; } }
  </style>
</head>
<body>
  <h1>${esc(trip.name)}</h1>
  <div class="meta">
    Destination: <strong>${esc(trip.destination_city)}, ${esc(trip.destination_state)}</strong> |
    Dates: <strong>${esc(trip.start_date)} to ${esc(trip.end_date)}</strong> |
    Budget: <strong>$${trip.budget_usd.toFixed(0)}</strong> (Planned/Spent: $${spent.toFixed(0)})
    ${overview?.home_drive_route ? ` | Drive from ${esc(overview.home_drive_route.from)}: ${overview.home_drive_route.distance_miles} mi` : ""}
  </div>
  ${trip.notes ? `<p style="font-size:12px;color:#334155;">${esc(trip.notes)}</p>` : ""}

  ${days
    .map((d) => {
      const dItems = items.filter((i) => i.day_number === d);
      return `<h2>Day ${d}</h2>
      <table>
        <thead><tr><th>Time</th><th>Category</th><th>Stop</th><th>Venue &amp; Address</th><th>Conf #</th><th>Est. Cost</th></tr></thead>
        <tbody>
          ${dItems
            .map(
              (it) => `<tr>
                <td>${esc(it.start_time || "Flexible")}</td>
                <td>${esc(it.category)}</td>
                <td><strong>${esc(it.title)}</strong>${it.notes ? `<br/><span style="color:#64748b;font-size:11px;">${esc(it.notes)}</span>` : ""}</td>
                <td>${esc(it.venue_name)}${it.address ? `<br/><span style="color:#64748b;font-size:11px;">${esc(it.address)}</span>` : ""}</td>
                <td>${it.confirmation_code ? `<span class="code">${esc(it.confirmation_code)}</span>` : "—"}</td>
                <td>${it.cost_usd > 0 ? `$${it.cost_usd.toFixed(0)}` : "—"}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    })
    .join("")}

  <h2>Packing Checklist</h2>
  <p style="font-size:12px;">
    ${packing.map((p) => `[${p.is_packed ? "x" : " "}] ${esc(p.item_name)} (${esc(p.category)})`).join(" &nbsp;&bull;&nbsp; ")}
  </p>
</body>
</html>`;

  win.document.open();
  win.document.write(html);
  win.document.close();
  win.focus();
  setTimeout(() => {
    if (!win.closed) win.print();
  }, 250);
}
