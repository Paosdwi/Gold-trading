// Widget: one glance — the XAU spot price, today's futures move, and the
// top gold-moving headline. Reads the same dashboard query as the app.

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { widgetId } from "./spaceTarget";
import { Glance, WidgetFrame } from "./widget-kit";

// Widget boxes are narrow and the kit truncates single lines hard; keep
// glance text short enough to fit instead of being cut mid-thought.
function shorten(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

export function Widget() {
  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: () => api.getDashboard({}) });
  const data = dashboard.data;
  const spot = data?.quotes.find((q) => q.key === "spot");
  const futures = data?.quotes.find((q) => q.key === "futures");
  const top = data?.headlines[0];
  const pct = futures?.changePercent ?? null;

  const caption =
    pct != null
      ? `期貨今日 ${pct >= 0 ? "▲" : "▼"} ${Math.abs(pct).toFixed(2)}%`
      : spot?.asOf
        ? `報價 ${new Date(spot.asOf).toLocaleString("zh-TW", { timeZone: "Asia/Taipei", hour: "2-digit", minute: "2-digit" })}`
        : undefined;

  return (
    <WidgetFrame>
      <div data-widget={widgetId ?? "default"} style={{ display: "contents" }}>
        <Glance
          label="XAU 現貨"
          value={
            spot?.price != null
              ? spot.price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
              : "—"
          }
          caption={caption}
          note={top ? shorten(top.title, 22) : undefined}
          rows={(data?.subtles ?? []).slice(0, 2).map((s) => ({
            id: String(s.id),
            title: shorten(s.title, 13),
            detail: s.category,
          }))}
        />
      </div>
    </WidgetFrame>
  );
}
