-- Internal audits with findings, management reviews with decisions, and the gap review a new edition of a standard
-- opens. An audit keeps the editions it was carried out against; nothing later changes them.

create table ims_audits (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    title text not null,
    scope text not null,
    criteria text not null,
    planned_on date not null,
    lead_auditor_id uuid not null references users(id),
    team text not null default '',
    status text not null default 'planned' check (status in ('planned','in_progress','reported')),
    revision integer not null default 1,
    editions jsonb not null,                        -- [{editionId, reference}] as they stood when the audit was planned
    started_at timestamptz,
    meeting_on date,
    meeting_attendees text not null default '',
    meeting_summary text not null default '',
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index ims_audits_site on ims_audits (site_id, planned_on desc);

-- The controls sampled, with their wording frozen at planning time.
create table ims_audit_controls (
    audit_id uuid not null references ims_audits(id),
    control_id uuid not null references ims_controls(id),
    edition_id uuid not null references standard_editions(id),
    reference text not null,
    clause_ref text not null,
    process text not null,
    sampled text not null default '',               -- what the auditor looked at
    primary key (audit_id, control_id)
);

create table ims_findings (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    audit_id uuid not null references ims_audits(id),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    number integer not null,
    kind text not null check (kind in ('major_nonconformity','minor_nonconformity','observation','opportunity')),
    control_id uuid references ims_controls(id),
    edition_id uuid not null references standard_editions(id),
    reference text not null,                        -- the edition's label when the finding was raised
    clause_ref text not null,
    requirement text not null,                      -- the site's own short wording of what is required
    objective_evidence text not null,
    owner_user_id uuid not null references users(id),
    status text not null default 'open' check (status in ('open','answered','closed')),
    revision integer not null default 1,
    correction text not null default '',
    cause text not null default '',
    answered_by uuid references users(id),
    answered_at timestamptz,
    closed_by uuid references users(id),
    closed_at timestamptz,
    closure_note text not null default '',
    reopen_count integer not null default 0,
    raised_by uuid not null references users(id),
    raised_at timestamptz not null default now(),
    unique (audit_id, number)
);
create index ims_findings_site on ims_findings (site_id, status);

create table ims_audit_reports (
    audit_id uuid not null references ims_audits(id),
    revision integer not null,
    snapshot jsonb not null,
    approved_by uuid not null references users(id),
    approved_at timestamptz not null default now(),
    primary key (audit_id, revision)
);

create table management_reviews (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    period_from date not null,
    period_to date not null,
    held_on date not null,
    chair_id uuid not null references users(id),
    attendees text not null,
    resource_needs text not null default '',
    status text not null default 'draft' check (status in ('draft','approved')),
    revision integer not null default 1,
    inputs jsonb,                                   -- frozen when the chair approves the minutes
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    approved_at timestamptz,
    check (period_to >= period_from)
);
create index management_reviews_site on management_reviews (site_id, held_on desc);

create table review_decisions (
    id uuid primary key default gen_random_uuid(),
    review_id uuid not null references management_reviews(id),
    site_id uuid not null references sites(id),
    decision text not null,
    owner_user_id uuid not null references users(id),
    due_on date not null,
    done_at timestamptz,
    done_by uuid references users(id),
    follow_up text not null default '',
    created_by uuid not null references users(id),
    created_at timestamptz not null default now()
);
create index review_decisions_open on review_decisions (site_id, due_on) where done_at is null;

create table gap_reviews (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    from_edition_id uuid not null references standard_editions(id),
    to_edition_id uuid not null references standard_editions(id),
    due_on date not null,
    status text not null default 'open' check (status in ('open','closed')),
    opened_by uuid not null references users(id),
    opened_at timestamptz not null default now(),
    closed_by uuid references users(id),
    closed_at timestamptz
);
create unique index gap_reviews_pair on gap_reviews (site_id, from_edition_id, to_edition_id);

create table gap_review_items (
    id uuid primary key default gen_random_uuid(),
    review_id uuid not null references gap_reviews(id),
    control_id uuid references ims_controls(id),    -- the control under the earlier edition; null for a requirement new in this edition
    clause_ref text not null,
    summary text not null,
    owner_user_id uuid not null references users(id),
    due_on date not null,
    outcome text not null default 'pending' check (outcome in ('pending','carried_over','revised','new_control','not_applicable')),
    note text not null default '',
    new_control_id uuid references ims_controls(id),
    resolved_by uuid references users(id),
    resolved_at timestamptz
);
create index gap_review_items_review on gap_review_items (review_id, clause_ref);

alter table actions drop constraint actions_source_type_check;
alter table actions add constraint actions_source_type_check check (source_type in
 ('observation','inspection_answer','incident','root_cause','examination','committee_recommendation','permit_audit','manual',
  'environmental_exception','audit_finding'));

alter table evidence_links drop constraint evidence_links_record_type_check;
alter table evidence_links add constraint evidence_links_record_type_check check (record_type in
 ('observation','action','incident','inspection_run','examination','permit','site_form','env_result','env_exception','plant_report',
  'audit','management_review'));
