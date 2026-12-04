create table form_templates (
  id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id), kind text not null, title text not null,
  revision int not null, procedure_ref text not null, fields jsonb not null, signers jsonb not null,
  author uuid not null references users(id), approver uuid references users(id), approved_at timestamptz,
  unique(site_id,kind,revision)
);
create table site_forms (
  id uuid primary key default gen_random_uuid(), client_id uuid not null unique, site_id uuid not null references sites(id),
  case_no text not null unique, template_id uuid not null references form_templates(id), answers jsonb not null,
  evidence jsonb, author uuid not null references users(id), state text not null default 'submitted', created_at timestamptz not null default now()
);
create table form_signatures (
  form_id uuid not null references site_forms(id), ordinal integer not null, signer uuid not null references users(id),
  role text not null, at timestamptz not null default now(), primary key(form_id,ordinal), unique(form_id,signer)
);
create table shift_report_copies (
  id uuid primary key default gen_random_uuid(), series_id uuid not null, revision integer not null, site_id uuid not null references sites(id),
  filters jsonb not null, snapshot jsonb not null, submitted_by uuid not null references users(id), submitted_at timestamptz not null default now(),
  unique(series_id,revision)
);
create index site_forms_scope on site_forms(site_id,created_at);
alter table work_permits add column department_id uuid references departments(id);
alter table assets add column department_id uuid references departments(id);
alter table incidents add column high_potential boolean not null default false;
