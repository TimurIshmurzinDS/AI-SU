--
-- PostgreSQL database dump
--

\restrict G6f0EbZDMgXmeavu9pGwhCzwChOoDN7uzpAkDYPaf184eA5q5tqKztJBYjcSBFN

-- Dumped from database version 16.15 (Debian 16.15-1.pgdg13+2)
-- Dumped by pg_dump version 18.1

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: bridge_energy_relation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bridge_energy_relation (
    relation_id text NOT NULL,
    subject_entity_id text NOT NULL,
    predicate text NOT NULL,
    object_entity_id text NOT NULL,
    relation_status text DEFAULT 'ACTIVE'::text NOT NULL,
    share_percent double precision,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: bridge_entity_alias; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bridge_entity_alias (
    alias_id text NOT NULL,
    entity_id text NOT NULL,
    alias text NOT NULL,
    normalized_alias text NOT NULL,
    source_id text,
    asset_id text,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: bridge_hydro_scope_entity; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bridge_hydro_scope_entity (
    entity_id text NOT NULL,
    scope_name text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_document; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_document (
    asset_id text NOT NULL,
    source_id text,
    region_id text,
    original_filename text,
    source_url text,
    publication_date date,
    detected_format text,
    detected_mime_type text,
    sha256 text,
    bronze_path text,
    retrieved_at timestamp with time zone,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_energy_facility; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_energy_facility (
    entity_id text NOT NULL,
    facility_type text NOT NULL,
    source_type text,
    gem_location_id text,
    capacity_mw double precision,
    facility_status text,
    technology text,
    fuel text,
    latitude double precision,
    longitude double precision,
    coordinate_crs text,
    coordinate_mode text,
    coordinate_variants jsonb DEFAULT '[]'::jsonb NOT NULL,
    location_accuracy text,
    wkt text,
    map_ready boolean DEFAULT false NOT NULL,
    city text,
    local_area text,
    major_area text,
    wiki_url text,
    unit_count integer,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_energy_unit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_energy_unit (
    entity_id text NOT NULL,
    facility_entity_id text NOT NULL,
    gem_location_id text,
    gem_unit_id text,
    capacity_mw double precision,
    unit_status text,
    start_year integer,
    retired_year integer,
    technology text,
    fuel text,
    latitude double precision,
    longitude double precision,
    coordinate_crs text,
    coordinate_mode text,
    location_accuracy text,
    wkt text,
    map_ready boolean DEFAULT false NOT NULL,
    wiki_url text,
    source_record jsonb DEFAULT '{}'::jsonb NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_entity; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_entity (
    entity_id text NOT NULL,
    entity_type text NOT NULL,
    canonical_name text NOT NULL,
    normalized_name text NOT NULL,
    region_id text,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_hydro_registry_contact; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_hydro_registry_contact (
    station_entity_id text NOT NULL,
    organization_entity_id text,
    bin text,
    phones jsonb DEFAULT '[]'::jsonb NOT NULL,
    emails jsonb DEFAULT '[]'::jsonb NOT NULL,
    administrative_address text,
    postal_address text,
    region_name text,
    district_name text,
    raw_contact_text text,
    raw_email_text text,
    source_name text NOT NULL,
    source_sheet text,
    source_row integer,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    phone_parse_warnings jsonb DEFAULT '[]'::jsonb NOT NULL
);


--
-- Name: dim_parameter; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_parameter (
    parameter_id text NOT NULL,
    domain text NOT NULL,
    parameter_name text NOT NULL,
    canonical_unit text,
    value_type text DEFAULT 'mixed'::text NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_region; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_region (
    region_id text NOT NULL,
    region_name text NOT NULL,
    country_code text DEFAULT 'KZ'::text,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dim_source; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dim_source (
    source_id text NOT NULL,
    source_name text NOT NULL,
    source_type text,
    base_url text,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: dwh_load_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dwh_load_log (
    load_id bigint NOT NULL,
    asset_id text,
    source_name text,
    status text NOT NULL,
    canonical_fact_count integer DEFAULT 0 NOT NULL,
    loaded_fact_count integer DEFAULT 0 NOT NULL,
    loaded_entity_count integer DEFAULT 0 NOT NULL,
    message text,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone
);


--
-- Name: dwh_load_log_load_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.dwh_load_log_load_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: dwh_load_log_load_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.dwh_load_log_load_id_seq OWNED BY public.dwh_load_log.load_id;


--
-- Name: fact_hydropower_generation_quarterly; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_hydropower_generation_quarterly (
    station_entity_id text NOT NULL,
    year integer NOT NULL,
    quarter integer NOT NULL,
    generation_value double precision,
    source_name text NOT NULL,
    source_sheet text,
    source_row integer,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    generation_value_raw text,
    generation_unit text,
    unit_status text DEFAULT 'UNSPECIFIED_IN_SOURCE'::text NOT NULL,
    source_column text,
    source_cell_type text
);


--
-- Name: fact_hydropower_tariff; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_hydropower_tariff (
    station_entity_id text NOT NULL,
    tariff_value double precision,
    tariff_value_raw text,
    tariff_unit text,
    unit_status text DEFAULT 'UNSPECIFIED_IN_SOURCE'::text NOT NULL,
    source_column text,
    source_name text NOT NULL,
    source_sheet text,
    source_row integer,
    quality_flags jsonb DEFAULT '[]'::jsonb NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: fact_hydropower_workforce; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_hydropower_workforce (
    station_entity_id text NOT NULL,
    female_jobs integer,
    male_jobs integer,
    total_jobs integer,
    female_jobs_raw text,
    male_jobs_raw text,
    total_jobs_derivation text,
    source_name text NOT NULL,
    source_sheet text,
    source_row integer,
    quality_flags jsonb DEFAULT '[]'::jsonb NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT fact_hydropower_workforce_female_jobs_check CHECK (((female_jobs IS NULL) OR (female_jobs >= 0))),
    CONSTRAINT fact_hydropower_workforce_male_jobs_check CHECK (((male_jobs IS NULL) OR (male_jobs >= 0))),
    CONSTRAINT fact_hydropower_workforce_total_jobs_check CHECK (((total_jobs IS NULL) OR (total_jobs >= 0)))
);


--
-- Name: fact_observation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_observation (
    canonical_fact_id text NOT NULL,
    entity_id text NOT NULL,
    parameter_id text NOT NULL,
    region_id text,
    observation_date date,
    value_numeric double precision,
    value_text text,
    value_json jsonb,
    unit text,
    domain text NOT NULL,
    canonical_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT fact_observation_check CHECK ((((
CASE
    WHEN (value_numeric IS NOT NULL) THEN 1
    ELSE 0
END +
CASE
    WHEN (value_text IS NOT NULL) THEN 1
    ELSE 0
END) +
CASE
    WHEN (value_json IS NOT NULL) THEN 1
    ELSE 0
END) <= 1))
);


--
-- Name: fact_provenance; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_provenance (
    canonical_fact_id text NOT NULL,
    asset_id text NOT NULL,
    source_id text,
    evidence_id text NOT NULL,
    validation_score double precision,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: vw_energy_map_points; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_energy_map_points AS
 SELECT f.entity_id AS point_entity_id,
    f.entity_id AS facility_entity_id,
    'facility'::text AS point_type,
    e.canonical_name AS point_name,
    e.canonical_name AS facility_name,
    f.facility_type,
    f.source_type,
    f.capacity_mw,
    f.facility_status AS status,
    f.latitude,
    f.longitude,
    f.coordinate_crs,
    f.location_accuracy,
    f.gem_location_id,
    NULL::text AS gem_unit_id,
    r.region_name
   FROM ((public.dim_energy_facility f
     JOIN public.dim_entity e ON ((e.entity_id = f.entity_id)))
     LEFT JOIN public.dim_region r ON ((r.region_id = e.region_id)))
  WHERE ((f.latitude IS NOT NULL) AND (f.longitude IS NOT NULL))
UNION ALL
 SELECT u.entity_id AS point_entity_id,
    u.facility_entity_id,
    'unit'::text AS point_type,
    ue.canonical_name AS point_name,
    fe.canonical_name AS facility_name,
    f.facility_type,
    f.source_type,
    u.capacity_mw,
    u.unit_status AS status,
    u.latitude,
    u.longitude,
    u.coordinate_crs,
    u.location_accuracy,
    u.gem_location_id,
    u.gem_unit_id,
    r.region_name
   FROM ((((public.dim_energy_unit u
     JOIN public.dim_entity ue ON ((ue.entity_id = u.entity_id)))
     JOIN public.dim_energy_facility f ON ((f.entity_id = u.facility_entity_id)))
     JOIN public.dim_entity fe ON ((fe.entity_id = f.entity_id)))
     LEFT JOIN public.dim_region r ON ((r.region_id = ue.region_id)))
  WHERE ((u.latitude IS NOT NULL) AND (u.longitude IS NOT NULL));


--
-- Name: vw_hydro_registry_directory; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydro_registry_directory AS
 SELECT e.canonical_name AS station_name,
    c.station_entity_id,
    c.bin,
    org.canonical_name AS organization_name,
    c.organization_entity_id,
    c.phones,
    c.phone_parse_warnings,
    c.emails,
    c.administrative_address,
    c.postal_address,
    c.region_name,
    c.district_name,
    f.capacity_mw,
    f.latitude,
    f.longitude,
    f.facility_status,
    c.source_row
   FROM (((public.dim_hydro_registry_contact c
     JOIN public.dim_entity e ON ((e.entity_id = c.station_entity_id)))
     LEFT JOIN public.dim_entity org ON ((org.entity_id = c.organization_entity_id)))
     LEFT JOIN public.dim_energy_facility f ON ((f.entity_id = c.station_entity_id)));


--
-- Name: vw_hydro_scope_entities; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydro_scope_entities AS
 SELECT e.entity_id,
    e.entity_type,
    e.canonical_name,
    e.normalized_name,
    e.region_id,
    e.status,
    e.metadata,
    e.created_at,
    e.updated_at,
    s.scope_name
   FROM (public.dim_entity e
     JOIN public.bridge_hydro_scope_entity s ON ((s.entity_id = e.entity_id)));


--
-- Name: vw_hydro_scope_observations; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydro_scope_observations AS
 SELECT o.canonical_fact_id,
    o.entity_id,
    o.parameter_id,
    o.region_id,
    o.observation_date,
    o.value_numeric,
    o.value_text,
    o.value_json,
    o.unit,
    o.domain,
    o.canonical_metadata,
    o.first_seen_at,
    o.updated_at
   FROM (public.fact_observation o
     JOIN public.bridge_hydro_scope_entity s ON ((s.entity_id = o.entity_id)));


--
-- Name: vw_hydropower_generation_registry; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydropower_generation_registry AS
 SELECT e.canonical_name AS station_name,
    g.station_entity_id,
    g.year,
    g.quarter,
    g.generation_value,
    g.generation_value_raw,
    g.generation_unit,
    g.unit_status,
    g.source_column,
    g.source_cell_type,
    g.source_row,
    g.source_name
   FROM (public.fact_hydropower_generation_quarterly g
     JOIN public.dim_entity e ON ((e.entity_id = g.station_entity_id)));


--
-- Name: vw_hydropower_tariff_registry; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydropower_tariff_registry AS
 SELECT e.canonical_name AS station_name,
    t.station_entity_id,
    t.tariff_value,
    t.tariff_value_raw,
    t.tariff_unit,
    t.unit_status,
    t.quality_flags,
    t.source_row,
    t.source_name
   FROM (public.fact_hydropower_tariff t
     JOIN public.dim_entity e ON ((e.entity_id = t.station_entity_id)));


--
-- Name: vw_hydropower_topology; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydropower_topology AS
 SELECT f.entity_id AS facility_entity_id,
    e.canonical_name AS facility_name,
    f.capacity_mw,
    f.latitude,
    f.longitude,
    f.facility_status AS status,
    max(
        CASE
            WHEN (rel.predicate = 'LOCATED_ON'::text) THEN target.canonical_name
            ELSE NULL::text
        END) AS river_name,
    max(
        CASE
            WHEN ((rel.predicate = 'LOCATED_IN'::text) AND (target.entity_type = 'region'::text)) THEN target.canonical_name
            ELSE NULL::text
        END) AS region_name,
    max(
        CASE
            WHEN (rel.predicate = 'USES_RESERVOIR'::text) THEN target.canonical_name
            ELSE NULL::text
        END) AS reservoir_name
   FROM (((public.dim_energy_facility f
     JOIN public.dim_entity e ON ((e.entity_id = f.entity_id)))
     LEFT JOIN public.bridge_energy_relation rel ON (((rel.subject_entity_id = f.entity_id) AND (rel.predicate = ANY (ARRAY['LOCATED_ON'::text, 'LOCATED_IN'::text, 'USES_RESERVOIR'::text])))))
     LEFT JOIN public.dim_entity target ON ((target.entity_id = rel.object_entity_id)))
  WHERE (f.facility_type = 'hydropower_plant'::text)
  GROUP BY f.entity_id, e.canonical_name, f.capacity_mw, f.latitude, f.longitude, f.facility_status;


--
-- Name: vw_hydropower_workforce_registry; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_hydropower_workforce_registry AS
 SELECT e.canonical_name AS station_name,
    w.station_entity_id,
    w.female_jobs,
    w.male_jobs,
    w.total_jobs,
    w.total_jobs_derivation,
    w.quality_flags,
    w.source_row,
    w.source_name
   FROM (public.fact_hydropower_workforce w
     JOIN public.dim_entity e ON ((e.entity_id = w.station_entity_id)));


--
-- Name: dwh_load_log load_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dwh_load_log ALTER COLUMN load_id SET DEFAULT nextval('public.dwh_load_log_load_id_seq'::regclass);


--
-- Name: bridge_energy_relation bridge_energy_relation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_energy_relation
    ADD CONSTRAINT bridge_energy_relation_pkey PRIMARY KEY (relation_id);


--
-- Name: bridge_entity_alias bridge_entity_alias_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_entity_alias
    ADD CONSTRAINT bridge_entity_alias_pkey PRIMARY KEY (alias_id);


--
-- Name: bridge_hydro_scope_entity bridge_hydro_scope_entity_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_hydro_scope_entity
    ADD CONSTRAINT bridge_hydro_scope_entity_pkey PRIMARY KEY (entity_id);


--
-- Name: dim_document dim_document_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_document
    ADD CONSTRAINT dim_document_pkey PRIMARY KEY (asset_id);


--
-- Name: dim_energy_facility dim_energy_facility_gem_location_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_facility
    ADD CONSTRAINT dim_energy_facility_gem_location_id_key UNIQUE (gem_location_id);


--
-- Name: dim_energy_facility dim_energy_facility_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_facility
    ADD CONSTRAINT dim_energy_facility_pkey PRIMARY KEY (entity_id);


--
-- Name: dim_energy_unit dim_energy_unit_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_unit
    ADD CONSTRAINT dim_energy_unit_pkey PRIMARY KEY (entity_id);


--
-- Name: dim_entity dim_entity_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_entity
    ADD CONSTRAINT dim_entity_pkey PRIMARY KEY (entity_id);


--
-- Name: dim_hydro_registry_contact dim_hydro_registry_contact_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_hydro_registry_contact
    ADD CONSTRAINT dim_hydro_registry_contact_pkey PRIMARY KEY (station_entity_id);


--
-- Name: dim_parameter dim_parameter_domain_parameter_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_parameter
    ADD CONSTRAINT dim_parameter_domain_parameter_name_key UNIQUE (domain, parameter_name);


--
-- Name: dim_parameter dim_parameter_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_parameter
    ADD CONSTRAINT dim_parameter_pkey PRIMARY KEY (parameter_id);


--
-- Name: dim_region dim_region_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_region
    ADD CONSTRAINT dim_region_pkey PRIMARY KEY (region_id);


--
-- Name: dim_region dim_region_region_name_country_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_region
    ADD CONSTRAINT dim_region_region_name_country_code_key UNIQUE (region_name, country_code);


--
-- Name: dim_source dim_source_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_source
    ADD CONSTRAINT dim_source_pkey PRIMARY KEY (source_id);


--
-- Name: dim_source dim_source_source_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_source
    ADD CONSTRAINT dim_source_source_name_key UNIQUE (source_name);


--
-- Name: dwh_load_log dwh_load_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dwh_load_log
    ADD CONSTRAINT dwh_load_log_pkey PRIMARY KEY (load_id);


--
-- Name: fact_hydropower_generation_quarterly fact_hydropower_generation_quarterly_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_generation_quarterly
    ADD CONSTRAINT fact_hydropower_generation_quarterly_pkey PRIMARY KEY (station_entity_id, year, quarter, source_name);


--
-- Name: fact_hydropower_tariff fact_hydropower_tariff_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_tariff
    ADD CONSTRAINT fact_hydropower_tariff_pkey PRIMARY KEY (station_entity_id, source_name);


--
-- Name: fact_hydropower_workforce fact_hydropower_workforce_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_workforce
    ADD CONSTRAINT fact_hydropower_workforce_pkey PRIMARY KEY (station_entity_id, source_name);


--
-- Name: fact_observation fact_observation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_observation
    ADD CONSTRAINT fact_observation_pkey PRIMARY KEY (canonical_fact_id);


--
-- Name: fact_provenance fact_provenance_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_provenance
    ADD CONSTRAINT fact_provenance_pkey PRIMARY KEY (canonical_fact_id, asset_id, evidence_id);


--
-- Name: idx_bridge_energy_relation_object; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_bridge_energy_relation_object ON public.bridge_energy_relation USING btree (object_entity_id, predicate);


--
-- Name: idx_bridge_energy_relation_subject; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_bridge_energy_relation_subject ON public.bridge_energy_relation USING btree (subject_entity_id, predicate);


--
-- Name: idx_bridge_entity_alias_asset; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_bridge_entity_alias_asset ON public.bridge_entity_alias USING btree (asset_id);


--
-- Name: idx_bridge_entity_alias_lookup; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_bridge_entity_alias_lookup ON public.bridge_entity_alias USING btree (entity_id, normalized_alias);


--
-- Name: idx_dim_energy_facility_coordinates; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_dim_energy_facility_coordinates ON public.dim_energy_facility USING btree (latitude, longitude) WHERE ((latitude IS NOT NULL) AND (longitude IS NOT NULL));


--
-- Name: idx_dim_energy_facility_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_dim_energy_facility_type ON public.dim_energy_facility USING btree (facility_type);


--
-- Name: idx_dim_energy_unit_coordinates; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_dim_energy_unit_coordinates ON public.dim_energy_unit USING btree (latitude, longitude) WHERE ((latitude IS NOT NULL) AND (longitude IS NOT NULL));


--
-- Name: idx_dim_energy_unit_facility; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_dim_energy_unit_facility ON public.dim_energy_unit USING btree (facility_entity_id);


--
-- Name: idx_dim_entity_lookup; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_dim_entity_lookup ON public.dim_entity USING btree (entity_type, normalized_name, region_id);


--
-- Name: idx_fact_observation_entity_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_fact_observation_entity_date ON public.fact_observation USING btree (entity_id, observation_date);


--
-- Name: idx_fact_observation_parameter_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_fact_observation_parameter_date ON public.fact_observation USING btree (parameter_id, observation_date);


--
-- Name: idx_fact_observation_region_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_fact_observation_region_date ON public.fact_observation USING btree (region_id, observation_date);


--
-- Name: idx_fact_provenance_asset; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_fact_provenance_asset ON public.fact_provenance USING btree (asset_id);


--
-- Name: idx_hpp_generation_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hpp_generation_period ON public.fact_hydropower_generation_quarterly USING btree (year, quarter);


--
-- Name: idx_hpp_tariff_source; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hpp_tariff_source ON public.fact_hydropower_tariff USING btree (source_name);


--
-- Name: idx_hpp_workforce_source; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hpp_workforce_source ON public.fact_hydropower_workforce USING btree (source_name);


--
-- Name: idx_hydro_registry_contact_bin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hydro_registry_contact_bin ON public.dim_hydro_registry_contact USING btree (bin);


--
-- Name: idx_hydro_registry_contact_org; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hydro_registry_contact_org ON public.dim_hydro_registry_contact USING btree (organization_entity_id);


--
-- Name: uq_dim_energy_unit_gem_unit; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_dim_energy_unit_gem_unit ON public.dim_energy_unit USING btree (gem_unit_id) WHERE ((gem_unit_id IS NOT NULL) AND (gem_unit_id <> ''::text));


--
-- Name: bridge_energy_relation bridge_energy_relation_object_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_energy_relation
    ADD CONSTRAINT bridge_energy_relation_object_entity_id_fkey FOREIGN KEY (object_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: bridge_energy_relation bridge_energy_relation_subject_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_energy_relation
    ADD CONSTRAINT bridge_energy_relation_subject_entity_id_fkey FOREIGN KEY (subject_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: bridge_entity_alias bridge_entity_alias_asset_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_entity_alias
    ADD CONSTRAINT bridge_entity_alias_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES public.dim_document(asset_id);


--
-- Name: bridge_entity_alias bridge_entity_alias_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_entity_alias
    ADD CONSTRAINT bridge_entity_alias_entity_id_fkey FOREIGN KEY (entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: bridge_entity_alias bridge_entity_alias_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_entity_alias
    ADD CONSTRAINT bridge_entity_alias_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.dim_source(source_id);


--
-- Name: bridge_hydro_scope_entity bridge_hydro_scope_entity_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bridge_hydro_scope_entity
    ADD CONSTRAINT bridge_hydro_scope_entity_entity_id_fkey FOREIGN KEY (entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: dim_document dim_document_region_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_document
    ADD CONSTRAINT dim_document_region_id_fkey FOREIGN KEY (region_id) REFERENCES public.dim_region(region_id);


--
-- Name: dim_document dim_document_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_document
    ADD CONSTRAINT dim_document_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.dim_source(source_id);


--
-- Name: dim_energy_facility dim_energy_facility_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_facility
    ADD CONSTRAINT dim_energy_facility_entity_id_fkey FOREIGN KEY (entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: dim_energy_unit dim_energy_unit_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_unit
    ADD CONSTRAINT dim_energy_unit_entity_id_fkey FOREIGN KEY (entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: dim_energy_unit dim_energy_unit_facility_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_energy_unit
    ADD CONSTRAINT dim_energy_unit_facility_entity_id_fkey FOREIGN KEY (facility_entity_id) REFERENCES public.dim_energy_facility(entity_id) ON DELETE CASCADE;


--
-- Name: dim_entity dim_entity_region_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_entity
    ADD CONSTRAINT dim_entity_region_id_fkey FOREIGN KEY (region_id) REFERENCES public.dim_region(region_id);


--
-- Name: dim_hydro_registry_contact dim_hydro_registry_contact_organization_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_hydro_registry_contact
    ADD CONSTRAINT dim_hydro_registry_contact_organization_entity_id_fkey FOREIGN KEY (organization_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE SET NULL;


--
-- Name: dim_hydro_registry_contact dim_hydro_registry_contact_station_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dim_hydro_registry_contact
    ADD CONSTRAINT dim_hydro_registry_contact_station_entity_id_fkey FOREIGN KEY (station_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: fact_hydropower_generation_quarterly fact_hydropower_generation_quarterly_station_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_generation_quarterly
    ADD CONSTRAINT fact_hydropower_generation_quarterly_station_entity_id_fkey FOREIGN KEY (station_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: fact_hydropower_tariff fact_hydropower_tariff_station_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_tariff
    ADD CONSTRAINT fact_hydropower_tariff_station_entity_id_fkey FOREIGN KEY (station_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: fact_hydropower_workforce fact_hydropower_workforce_station_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_hydropower_workforce
    ADD CONSTRAINT fact_hydropower_workforce_station_entity_id_fkey FOREIGN KEY (station_entity_id) REFERENCES public.dim_entity(entity_id) ON DELETE CASCADE;


--
-- Name: fact_observation fact_observation_entity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_observation
    ADD CONSTRAINT fact_observation_entity_id_fkey FOREIGN KEY (entity_id) REFERENCES public.dim_entity(entity_id);


--
-- Name: fact_observation fact_observation_parameter_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_observation
    ADD CONSTRAINT fact_observation_parameter_id_fkey FOREIGN KEY (parameter_id) REFERENCES public.dim_parameter(parameter_id);


--
-- Name: fact_observation fact_observation_region_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_observation
    ADD CONSTRAINT fact_observation_region_id_fkey FOREIGN KEY (region_id) REFERENCES public.dim_region(region_id);


--
-- Name: fact_provenance fact_provenance_asset_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_provenance
    ADD CONSTRAINT fact_provenance_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES public.dim_document(asset_id);


--
-- Name: fact_provenance fact_provenance_canonical_fact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_provenance
    ADD CONSTRAINT fact_provenance_canonical_fact_id_fkey FOREIGN KEY (canonical_fact_id) REFERENCES public.fact_observation(canonical_fact_id) ON DELETE CASCADE;


--
-- Name: fact_provenance fact_provenance_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_provenance
    ADD CONSTRAINT fact_provenance_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.dim_source(source_id);


--
-- PostgreSQL database dump complete
--

\unrestrict G6f0EbZDMgXmeavu9pGwhCzwChOoDN7uzpAkDYPaf184eA5q5tqKztJBYjcSBFN

