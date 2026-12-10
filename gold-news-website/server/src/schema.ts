// Drizzle schema for this space.
//
// This file declares the typed shape of your tables — the runtime view
// your action handlers query against. The SQL files under drizzle/ are
// the operations that, applied in order at build time, land app.db at
// that shape. Migrations are not auto-generated from this file (rename
// vs drop-and-create is ambiguous, and we keep migration semantics
// explicit), so when you change the schema you also write the
// corresponding SQL in a new migration.
//
// Workflow when adding a column:
//   1. Add the column here.
//   2. Call the `web_artifacts.new_migration` tool with `name: "add <thing>"`.
//   3. Edit the resulting drizzle/<NNNN>_*.sql with the ALTER TABLE that
//      lands app.db at the new shape. Multiple statements in one file?
//      Separate them with the literal drizzle marker on its own line.
//      The new file is empty; you write the SQL straight in.
//   4. Call the `web_artifacts.build` tool to apply the migration and rebuild.
//
// See https://orm.drizzle.team/docs/sql-schema-declaration for column types.

import { integer, real, sqliteTable, text } from "drizzle-orm/sqlite-core";

// Latest quote per instrument key: "spot" (XAU spot), "futures" (GC=F),
// "GLD", "UUP" (dollar proxy), "TLT" (long-yield proxy). Only the refresh
// writes here; a failed refresh keeps the previous snapshot.
export const quotes = sqliteTable("quotes", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  key: text("key").notNull(),
  name: text("name").notNull(),
  price: real("price"),
  change: real("change"),
  changePercent: real("change_percent"),
  high: real("high"),
  low: real("low"),
  asOf: text("as_of"),
  fetchedAt: integer("fetched_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

// Daily closes for the COMEX gold futures (GC=F) chart series.
export const chartPoints = sqliteTable("chart_points", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  date: text("date").notNull(),
  close: real("close").notNull(),
});

// One distilled news row. kind = "headline" (major gold-moving news) or
// "subtle" (細微變化 signals, which also fill whatChanged / vsBefore).
// sourceUrl is always copied verbatim from the search result the row was
// distilled from — never model-generated.
export const articles = sqliteTable("articles", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  kind: text("kind", { enum: ["headline", "subtle"] }).notNull(),
  title: text("title").notNull(),
  summary: text("summary").notNull(),
  category: text("category").notNull(),
  impact: text("impact", { enum: ["bullish", "bearish", "neutral"] }).notNull(),
  strength: integer("strength").notNull().default(1),
  nature: text("nature", { enum: ["fact", "expectation", "inference"] }).notNull(),
  impactNote: text("impact_note").notNull(),
  whatChanged: text("what_changed"),
  vsBefore: text("vs_before"),
  sourceName: text("source_name").notNull(),
  sourceUrl: text("source_url").notNull(),
  freshness: text("freshness"),
  fetchedAt: integer("fetched_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});
