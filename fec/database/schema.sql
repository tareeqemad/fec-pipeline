-- FEC database, schema v1.5 with donor identity status
-- PostgreSQL 18 or later; pg_trgm, cube, earthdistance.

-- Occupation categories
CREATE TABLE occupation_categories (
    occupation_category_id  SERIAL  PRIMARY KEY,
    name    TEXT    NOT NULL UNIQUE
);

-- Committees and organizations
CREATE TABLE committees (
    committee_id        SERIAL          PRIMARY KEY,
    committee_number    TEXT            UNIQUE,
    committee_name      TEXT            NOT NULL,
    committee_short     TEXT,
    raised              NUMERIC(15, 2)  CHECK (raised >= 0),
    spent               NUMERIC(15, 2)  CHECK (spent  >= 0),
    irs_990_link        TEXT,
    logo_path           TEXT
);

-- Donors
CREATE TABLE donors (
    donor_id        SERIAL  PRIMARY KEY,
    donor_key       TEXT    NOT NULL UNIQUE,
    identity_status TEXT    NOT NULL CHECK (identity_status IN ('confirmed', 'held')),
    entity_type     TEXT    NOT NULL CHECK (entity_type IN ('INDIVIDUAL', 'ORGANIZATION', 'COMMITTEE/PAC')),
    first_name      TEXT,
    last_name       TEXT
);

-- Donor and company addresses
CREATE TABLE addresses (
    address_id  SERIAL              PRIMARY KEY,
    street_1    TEXT,
    street_2    TEXT,
    city        TEXT,
    state_code  TEXT,
    zip_code    TEXT,
    latitude    DOUBLE PRECISION    CHECK (latitude  BETWEEN  -90 AND  90),
    longitude   DOUBLE PRECISION    CHECK (longitude BETWEEN -180 AND 180)
);

-- Companies
CREATE TABLE employers (
    employer_id SERIAL  PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE,
    address_id  INT     REFERENCES addresses(address_id)
);

-- Donor addresses
CREATE TABLE donor_addresses (
    donor_address_id    SERIAL              PRIMARY KEY,
    donor_id            INT                 NOT NULL REFERENCES donors(donor_id),
    address_id          INT                 NOT NULL REFERENCES addresses(address_id)
);

-- Donor employment
CREATE TABLE donor_employments (
    donor_employment_id     SERIAL              PRIMARY KEY,
    donor_id                INT                 NOT NULL REFERENCES donors(donor_id),
    employer_id             INT                 REFERENCES employers(employer_id),
    occupation              TEXT,
    occupation_category_id  INT                 REFERENCES occupation_categories(occupation_category_id),
    -- What the filing states; NULL when it states no status.
    employer_status         TEXT                CHECK (employer_status IN (
                                                    'retired', 'self_employed', 'not_employed')),
    previous_employer_id    INT                 REFERENCES employers(employer_id),
    CONSTRAINT donor_employments_previous_only_retired CHECK (
        employer_status IS NOT DISTINCT FROM 'retired' OR previous_employer_id IS NULL
    ),
    -- Keep each filing's employment details separate.
    UNIQUE NULLS NOT DISTINCT (donor_id, employer_id, occupation, employer_status,
                               previous_employer_id, occupation_category_id)
);

-- The campaigns donors send earmarked gifts to, through a recipient committee
CREATE TABLE earmarked_committees (
    committee_id    TEXT    PRIMARY KEY,
    committee_name  TEXT    NOT NULL,
    candidate_name  TEXT,
    party           TEXT,
    office          TEXT    CHECK (office IN ('H', 'S', 'P')),
    state           TEXT,
    district        TEXT
);

-- Contributions: every receipt the FEC lists for the committees
CREATE TABLE contributions (
    sub_id              BIGINT          PRIMARY KEY,
    transaction_id      TEXT            NOT NULL,
    donor_id            INT             NOT NULL REFERENCES donors(donor_id),
    committee_id        INT             NOT NULL REFERENCES committees(committee_id),
    donor_address_id    INT             REFERENCES donor_addresses(donor_address_id),
    donor_employment_id INT             REFERENCES donor_employments(donor_employment_id),
    amount              NUMERIC(15, 2)  NOT NULL,
    receipt_date        DATE            NOT NULL,
    election_cycle      INTEGER         NOT NULL,
    -- NULL when the gift is for the recipient itself.
    earmarked_committee_id TEXT         REFERENCES earmarked_committees(committee_id)
);

-- Indexes
CREATE INDEX idx_donors_type ON donors (entity_type);
-- Names are stored as people read them (Haim Saban); searches compare them in capitals.
CREATE INDEX idx_donors_name ON donors (upper(last_name), upper(first_name));
CREATE INDEX idx_donors_name_search ON donors USING gin (last_name gin_trgm_ops);

CREATE INDEX idx_addresses_state ON addresses (state_code);
CREATE INDEX idx_addresses_zip ON addresses (zip_code);
-- Cities are stored as people read them (Los Angeles); searches compare them in capitals.
CREATE INDEX idx_addresses_city ON addresses (upper(city));

CREATE INDEX idx_donor_addr_donor ON donor_addresses (donor_id);
CREATE INDEX idx_donor_addr_address ON donor_addresses (address_id);

CREATE INDEX idx_jobs_donor ON donor_employments (donor_id);
CREATE INDEX idx_jobs_employer ON donor_employments (employer_id);
CREATE INDEX idx_jobs_category ON donor_employments (occupation_category_id);
CREATE INDEX idx_jobs_prev_employer ON donor_employments (previous_employer_id);

CREATE INDEX idx_contrib_committee ON contributions (committee_id);
CREATE INDEX idx_contrib_date ON contributions (receipt_date);
CREATE INDEX idx_contrib_earmark ON contributions (earmarked_committee_id);
CREATE INDEX idx_contrib_cycle ON contributions (election_cycle);
CREATE INDEX idx_contrib_address ON contributions (donor_address_id);
CREATE INDEX idx_contrib_job ON contributions (donor_employment_id);
CREATE INDEX idx_contrib_donor_date ON contributions (donor_id, receipt_date DESC);

CREATE INDEX idx_employers_name_search ON employers USING gin (name gin_trgm_ops);
CREATE INDEX idx_employers_address ON employers (address_id);

-- ZIP centres; the donor profile view falls back to them
CREATE TABLE zip_centroids (
    zip         TEXT                NOT NULL PRIMARY KEY,
    lat         DOUBLE PRECISION    NOT NULL CHECK (lat BETWEEN  -90 AND  90),
    lng         DOUBLE PRECISION    NOT NULL CHECK (lng BETWEEN -180 AND 180),
    source      TEXT                NOT NULL,
    fetched_at  TIMESTAMPTZ         DEFAULT now()
);

-- The county of each ZIP area; the giving view names it
CREATE TABLE zcta_county_rel (
    zcta5       TEXT    NOT NULL PRIMARY KEY,
    county_fips TEXT    NOT NULL,
    county_name TEXT    NOT NULL
);

-- Latest address of every donor: the one filed with their latest contribution.
CREATE OR REPLACE VIEW v_donor_current_address AS
SELECT DISTINCT ON (da.donor_id)
    da.donor_id,
    addr.address_id,
    addr.street_1,
    addr.street_2,
    addr.city,
    addr.state_code,
    addr.zip_code,
    addr.latitude,
    addr.longitude
FROM donor_addresses da
JOIN addresses addr ON addr.address_id = da.address_id
LEFT JOIN LATERAL (
    SELECT c.receipt_date, c.sub_id
    FROM contributions c
    WHERE c.donor_address_id = da.donor_address_id
    ORDER BY c.receipt_date DESC, c.sub_id DESC
    LIMIT 1
) latest ON true
ORDER BY
    da.donor_id,
    latest.receipt_date DESC NULLS LAST,
    latest.sub_id       DESC NULLS LAST,
    da.donor_address_id DESC;

-- Latest employment of every person, chosen the same way as the address.
CREATE OR REPLACE VIEW v_donor_current_employment AS
SELECT DISTINCT ON (e.donor_id)
    e.donor_id,
    e.donor_employment_id,
    e.employer_id,
    e.occupation,
    e.occupation_category_id,
    e.employer_status,
    e.previous_employer_id
FROM donor_employments e
LEFT JOIN LATERAL (
    SELECT c.receipt_date, c.sub_id
    FROM contributions c
    WHERE c.donor_employment_id = e.donor_employment_id
    ORDER BY c.receipt_date DESC, c.sub_id DESC
    LIMIT 1
) latest ON true
ORDER BY
    e.donor_id,
    latest.receipt_date DESC NULLS LAST,
    latest.sub_id       DESC NULLS LAST,
    e.donor_employment_id DESC;

-- Receipt totals for every key, including unresolved groups.
CREATE OR REPLACE VIEW v_receipt_group_stats AS
SELECT
    c.donor_id,
    COUNT(c.sub_id)                  AS donation_count,
    SUM(c.amount)                    AS total_amount,
    AVG(c.amount)                    AS avg_amount,
    MIN(c.receipt_date)              AS first_donation,
    MAX(c.receipt_date)              AS last_donation,
    COUNT(DISTINCT c.election_cycle) AS election_cycles,
    d.identity_status, d.entity_type, d.donor_key
FROM contributions c
JOIN donors d ON d.donor_id = c.donor_id
GROUP BY c.donor_id, d.donor_id;

-- Only counted donors have profiles.
CREATE OR REPLACE VIEW v_donor_stats AS
SELECT donor_id, donation_count, total_amount, avg_amount, first_donation, last_donation, election_cycles
FROM v_receipt_group_stats
WHERE identity_status = 'confirmed';

-- Donor profiles
CREATE OR REPLACE VIEW v_donor_profile AS
SELECT
    d.donor_id,
    d.donor_key,
    d.entity_type,
    d.first_name,
    d.last_name,
    s.donation_count,
    s.total_amount,
    s.avg_amount,
    s.first_donation,
    s.last_donation,
    s.election_cycles,
    a.street_1      AS current_street,
    a.street_2      AS current_street_2,
    a.city          AS current_city,
    a.state_code    AS current_state,
    a.zip_code      AS current_zip,
    -- Ungeocoded addresses (PO boxes) fall back to their ZIP.
    COALESCE(a.latitude, zc.lat)  AS current_lat,
    COALESCE(a.longitude, zc.lng) AS current_lng,
    emp.name        AS current_employer,
    e.occupation    AS current_occupation,
    oc.name         AS current_occ_category,
    e.employer_status,
    prev.name       AS previous_employer,
    d.identity_status
FROM donors d
JOIN v_donor_stats                   s    ON s.donor_id   = d.donor_id
LEFT JOIN v_donor_current_address    a    ON a.donor_id   = d.donor_id
LEFT JOIN zip_centroids              zc   ON zc.zip       = a.zip_code
LEFT JOIN v_donor_current_employment e    ON e.donor_id   = d.donor_id
LEFT JOIN employers                  emp  ON emp.employer_id           = e.employer_id
LEFT JOIN occupation_categories      oc   ON oc.occupation_category_id = e.occupation_category_id
LEFT JOIN employers                  prev ON prev.employer_id          = e.previous_employer_id;

-- Cached donor profiles
CREATE MATERIALIZED VIEW mv_donor_profile AS
SELECT * FROM v_donor_profile;

CREATE UNIQUE INDEX idx_profiles_donor ON mv_donor_profile (donor_id);
CREATE INDEX idx_profiles_key ON mv_donor_profile (donor_key);
CREATE INDEX idx_profiles_type ON mv_donor_profile (entity_type);
CREATE INDEX idx_profiles_total ON mv_donor_profile (total_amount DESC NULLS LAST);
CREATE INDEX idx_profiles_state_total ON mv_donor_profile (current_state, total_amount DESC NULLS LAST);
-- Text is stored as people read it (Los Angeles, Legal); searches compare it in capitals.
CREATE INDEX idx_profiles_category ON mv_donor_profile (upper(current_occ_category));
CREATE INDEX idx_profiles_city ON mv_donor_profile (upper(current_city));
CREATE INDEX idx_profiles_job ON mv_donor_profile (upper(current_occupation));
CREATE INDEX idx_profiles_location ON mv_donor_profile USING gist (ll_to_earth(current_lat, current_lng));

-- One row per contribution with its donor, committee, address and job: what the chatbot's analyses read
CREATE OR REPLACE VIEW giving AS
SELECT
    c.sub_id            AS receipt_id,
    d.donor_key,
    concat_ws(' ', d.first_name, d.last_name) AS donor_name,
    d.first_name,
    d.last_name,
    d.entity_type,
    cm.committee_short  AS committee,
    c.amount,
    c.receipt_date,
    c.election_cycle,
    a.state_code        AS state,
    a.city,
    a.zip_code          AS zip,
    zc.county_name      AS county,
    a.street_1          AS street,
    e.name              AS employer,
    -- The employer in capitals as space-padded words, & written AND: LIKE '% UBS %' matches whole words.
    ' ' || regexp_replace(replace(upper(e.name), '&', ' AND '), '[^A-Z0-9]+', ' ', 'g') || ' ' AS employer_words,
    de.occupation,
    oc.name             AS occupation_category,
    de.employer_status,
    pe.name             AS previous_employer,
    -- Whom an earmarked gift is for; NULL when it is for the committee itself.
    ec.committee_name   AS earmarked_committee,
    ec.candidate_name   AS earmarked_candidate,
    ec.party            AS earmarked_party,
    ec.office           AS earmarked_office,
    ec.state            AS earmarked_state,
    d.identity_status
FROM contributions c
JOIN donors                     d  ON d.donor_id   = c.donor_id
JOIN committees                 cm ON cm.committee_id = c.committee_id
JOIN donor_addresses            da ON da.donor_address_id = c.donor_address_id
JOIN addresses                  a  ON a.address_id = da.address_id
LEFT JOIN donor_employments     de ON de.donor_employment_id = c.donor_employment_id
LEFT JOIN employers             e  ON e.employer_id  = de.employer_id
LEFT JOIN employers             pe ON pe.employer_id = de.previous_employer_id
LEFT JOIN occupation_categories oc ON oc.occupation_category_id = de.occupation_category_id
LEFT JOIN zcta_county_rel       zc ON zc.zcta5 = a.zip_code
LEFT JOIN earmarked_committees  ec ON ec.committee_id = c.earmarked_committee_id;

-- Reference tables
CREATE TABLE us_states (
    state_fips  TEXT    NOT NULL PRIMARY KEY,
    code        TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL
);

CREATE TABLE zcta_state_rel (
    zcta5       TEXT    NOT NULL PRIMARY KEY,
    state_fips  TEXT    NOT NULL REFERENCES us_states(state_fips)
);

-- Leaders and key accomplices: one row per person and committee
CREATE TABLE leadership (
    leadership_id       SERIAL      PRIMARY KEY,
    committee_id        INTEGER     REFERENCES committees(committee_id),
    is_leader           BOOLEAN     NOT NULL,
    is_key_accomplice   BOOLEAN     NOT NULL,
    first_name          TEXT,
    last_name           TEXT        NOT NULL,
    city                TEXT,
    state_code          TEXT,
    sign                TEXT,
    subtitle            TEXT,
    body_text           TEXT,
    image_path          TEXT,
    display_order       INTEGER
);

-- Database descriptions
COMMENT ON TABLE occupation_categories IS 'Occupation groups.';
COMMENT ON TABLE committees            IS 'Committees and related organizations.';
COMMENT ON TABLE donors                IS 'Donor identities.';
COMMENT ON TABLE addresses             IS 'Shared donor and company addresses.';
COMMENT ON TABLE employers             IS 'Companies and their default addresses.';
COMMENT ON TABLE donor_addresses       IS 'Links between donors and addresses.';
COMMENT ON TABLE donor_employments     IS 'Donor employment details.';
COMMENT ON TABLE contributions         IS 'Contribution records linked to donors, committees, addresses and employment.';
COMMENT ON TABLE leadership            IS 'Leaders and key accomplices from leadership.csv, one row per person and committee, not linked to donors.';
COMMENT ON TABLE us_states             IS 'State FIPS codes, postal codes and names.';
COMMENT ON TABLE zcta_state_rel        IS 'ZIP Code Tabulation Areas and the state FIPS code of their county (from zcta_county_rel).';
COMMENT ON TABLE zip_centroids         IS 'ZIP coordinates for geocoding fallback.';
COMMENT ON COLUMN zip_centroids.fetched_at IS 'When the loader filled the row: zip_centroids.csv carries no date.';
COMMENT ON TABLE zcta_county_rel       IS 'ZIP Code Tabulation Areas and the county holding most of their land.';
COMMENT ON VIEW giving                 IS 'One row per contribution, flattened; the chatbot''s analyses read only this view.';

COMMENT ON COLUMN contributions.sub_id IS 'FEC record identifier.';
COMMENT ON COLUMN committees.committee_id IS 'Internal committee identifier.';
COMMENT ON COLUMN donor_employments.previous_employer_id IS 'Previous company for a retired donor.';
COMMENT ON COLUMN donor_employments.employer_status IS 'The work status the filing states: retired, self_employed or not_employed; NULL when it states none.';
COMMENT ON COLUMN donors.donor_key IS 'Donor identity key from the matching process.';
COMMENT ON COLUMN leadership.is_leader IS 'The person leads this committee.';
COMMENT ON COLUMN leadership.is_key_accomplice IS 'The key-accomplice card names this committee (NULL committee: the card names none).';
COMMENT ON COLUMN leadership.state_code IS 'US state of the city; NULL for a city abroad.';
COMMENT ON COLUMN leadership.sign IS 'Card symbol.';
COMMENT ON COLUMN leadership.display_order IS 'Card display order.';
