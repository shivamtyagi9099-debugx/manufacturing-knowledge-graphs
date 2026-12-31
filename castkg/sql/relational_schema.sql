-- The same data as a normalised RELATIONAL schema, for comparison with the graph.
-- Used by:  python -m castkg sql-demo   (SQLite, built into Python; standard SQL, so it
-- would also run on PostgreSQL or MySQL with at most small type changes).
--
-- Mapping rules (graph -> relational):
--   * every node label            -> one table, its id is the PRIMARY KEY
--   * a 1:N relationship          -> a FOREIGN KEY column on the "many" side
--                                    (Casting -CAST_ON-> Machine  =>  castings.machine_id)
--   * an M:N relationship         -> a join table with a composite PRIMARY KEY
--                                    (Defect -CAUSED_BY-> Cause  =>  defect_causes)
--   * relationship properties     -> columns of the join table (procedure_parts.qty)
--   * list properties (aliases)   -> a separate table to stay in First Normal Form (defect_aliases)
--
-- Only the tables needed by the demo queries are created. The graph needs none of the
-- join tables: a relationship is stored once, with pointers to both end nodes.

PRAGMA foreign_keys = ON;   -- SQLite checks foreign keys only when this is switched on

-- ------------------------------------------------------------------ entity tables
CREATE TABLE defects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL,
    location    TEXT NOT NULL CHECK (location IN ('surface', 'internal', 'internal_or_surface')),
    description TEXT NOT NULL
);

CREATE TABLE defect_aliases (          -- 1NF: one row per alias instead of 'a|b|c' in one cell
    defect_id TEXT NOT NULL REFERENCES defects(id),
    alias     TEXT NOT NULL,
    PRIMARY KEY (defect_id, alias)
);

CREATE TABLE causes (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL
);

CREATE TABLE procedures (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    kind  TEXT NOT NULL CHECK (kind IN ('corrective', 'repair', 'measurement')),
    steps TEXT NOT NULL
);

CREATE TABLE components (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    process     TEXT NOT NULL CHECK (process IN ('die_casting', 'body_panel'))
);

CREATE TABLE parts (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    component_id   TEXT NOT NULL REFERENCES components(id),     -- Part -PART_OF-> Component (N:1)
    unit_cost_inr  INTEGER NOT NULL CHECK (unit_cost_inr >= 0),
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days >= 0),
    simulated      TEXT NOT NULL CHECK (simulated IN ('true', 'false'))
);

CREATE TABLE bins (
    id        TEXT PRIMARY KEY,
    warehouse TEXT NOT NULL,
    aisle     TEXT NOT NULL,
    rack      TEXT NOT NULL,
    level     INTEGER NOT NULL
);

CREATE TABLE machines (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    line         TEXT NOT NULL,
    model        TEXT NOT NULL,
    tonnage_t    INTEGER NOT NULL CHECK (tonnage_t > 0),
    product      TEXT NOT NULL,
    commissioned INTEGER NOT NULL,
    process      TEXT NOT NULL CHECK (process IN ('die_casting', 'body_panel'))
);

CREATE TABLE dies (
    id               TEXT PRIMARY KEY,
    product          TEXT NOT NULL,
    product_name     TEXT NOT NULL,
    machine_id       TEXT NOT NULL REFERENCES machines(id),     -- Machine -RUNS-> Die
    rated_life_shots INTEGER NOT NULL CHECK (rated_life_shots > 0),
    shots_to_date    INTEGER NOT NULL CHECK (shots_to_date >= 0),
    last_maintenance DATE NOT NULL
);

CREATE TABLE inspection_methods (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    finds       TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE castings (
    id         TEXT PRIMARY KEY,
    product    TEXT NOT NULL,
    cast_date  DATE NOT NULL,
    shift      TEXT NOT NULL CHECK (shift IN ('A', 'B')),
    machine_id TEXT NOT NULL REFERENCES machines(id),           -- Casting -CAST_ON-> Machine
    die_id     TEXT NOT NULL REFERENCES dies(id)                -- Casting -CAST_IN-> Die
);

CREATE TABLE inspections (
    id         TEXT PRIMARY KEY,
    casting_id TEXT NOT NULL REFERENCES castings(id),           -- Inspection -INSPECTED-> Casting
    method_id  TEXT NOT NULL REFERENCES inspection_methods(id), -- Inspection -USED_METHOD-> Method
    date       DATE NOT NULL,
    shift      TEXT NOT NULL CHECK (shift IN ('A', 'B')),
    inspector  TEXT NOT NULL,
    result     TEXT NOT NULL CHECK (result IN ('pass', 'rework', 'scrap')),
    notes      TEXT
);

-- ------------------------------------------------------------------ relationship (join) tables
CREATE TABLE findings (                -- Inspection -FOUND {severity, zone}-> Defect   (M:N)
    inspection_id TEXT NOT NULL REFERENCES inspections(id),
    defect_id     TEXT NOT NULL REFERENCES defects(id),
    severity      TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'critical')),
    zone          TEXT NOT NULL,
    PRIMARY KEY (inspection_id, defect_id)
);

CREATE TABLE defect_causes (           -- Defect -CAUSED_BY-> Cause   (M:N)
    defect_id TEXT NOT NULL REFERENCES defects(id),
    cause_id  TEXT NOT NULL REFERENCES causes(id),
    PRIMARY KEY (defect_id, cause_id)
);

CREATE TABLE cause_procedures (        -- Cause -CORRECTED_BY-> Procedure   (M:N)
    cause_id     TEXT NOT NULL REFERENCES causes(id),
    procedure_id TEXT NOT NULL REFERENCES procedures(id),
    PRIMARY KEY (cause_id, procedure_id)
);

CREATE TABLE procedure_parts (         -- Procedure -REQUIRES {qty, note}-> Part   (M:N)
    procedure_id TEXT NOT NULL REFERENCES procedures(id),
    part_id      TEXT NOT NULL REFERENCES parts(id),
    qty          INTEGER NOT NULL CHECK (qty > 0),
    note         TEXT,
    PRIMARY KEY (procedure_id, part_id)
);

CREATE TABLE stock (                   -- Part -STOCKED_IN {qty_on_hand, ...}-> Bin   (M:N)
    part_id       TEXT NOT NULL REFERENCES parts(id),
    bin_id        TEXT NOT NULL REFERENCES bins(id),
    qty_on_hand   INTEGER NOT NULL CHECK (qty_on_hand >= 0),
    reorder_level INTEGER NOT NULL CHECK (reorder_level >= 0),
    last_counted  DATE,                -- not recorded for the body panel line (NULL)
    PRIMARY KEY (part_id, bin_id)
);

-- ------------------------------------------------------------------ indexes on the join columns
-- (a PRIMARY KEY already gives an index on its leading column; these cover the other direction)
CREATE INDEX idx_defect_causes_cause       ON defect_causes(cause_id);
CREATE INDEX idx_cause_procedures_proc     ON cause_procedures(procedure_id);
CREATE INDEX idx_procedure_parts_part      ON procedure_parts(part_id);
CREATE INDEX idx_findings_defect           ON findings(defect_id);
CREATE INDEX idx_inspections_casting       ON inspections(casting_id);
CREATE INDEX idx_inspections_date          ON inspections(date);
CREATE INDEX idx_castings_machine          ON castings(machine_id);
