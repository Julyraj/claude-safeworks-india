-- Site group, where an observation came from, and the permit approvers named when a site or department is set up.

-- 1. The site group. A safety officer approves a report and assigns it; from that moment it is posted to the site
--    group (site / department in-charge, department head / site manager, plant or project head). Before that only the
--    reporter and the safety team see it.
alter table observations add column if not exists shared_at timestamptz;
create index if not exists observations_shared on observations (site_id, shared_at) where shared_at is not null;
update observations o set shared_at = coalesce(o.triaged_at, o.received_at)
 where o.shared_at is null and o.status in ('action_assigned', 'closed')
   and exists (select 1 from actions a where a.source_type = 'observation' and a.source_id = o.id);

-- 2. Where the point came from. Workers' reports are general observations; a safety officer says whether theirs came
--    from a safety walk or from a checklist (and which one).
alter table observations add column if not exists origin text not null default 'general';
alter table observations drop constraint if exists observations_origin_check;
alter table observations add constraint observations_origin_check check (origin in ('general', 'safety_walk', 'checklist'));
alter table observations add column if not exists origin_run_id uuid references inspection_runs(id);
alter table observations add column if not exists origin_note text not null default '';
create index if not exists observations_origin on observations (site_id, origin, received_at);

-- 3. The department responsible. It follows the responsible person unless the safety officer names a department.
create or replace function sw_actions_department() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    new.department_id := coalesce(new.department_id, sw_department_of(new.owner_user_id));
  elsif new.owner_user_id is distinct from old.owner_user_id and new.department_id is not distinct from old.department_id then
    new.department_id := sw_department_of(new.owner_user_id);
  end if;
  return new;
end $$;

-- 4. Permit approvers. Named when the site or the department is set up: for a construction site the site in-charge or
--    site manager (department_id null = the whole site); for a plant the department head. The plant or project head
--    may always give this approval. A permit asks for it first, then goes to the safety officer.
create table if not exists permit_approvers (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organisations(id),
  site_id uuid not null references sites(id),
  department_id uuid references departments(id),
  user_id uuid not null references users(id),
  assigned_by uuid not null references users(id),
  assigned_at timestamptz not null default now(),
  ended_at timestamptz,
  ended_by uuid references users(id)
);
create unique index if not exists permit_approvers_one on permit_approvers
  (site_id, coalesce(department_id, '00000000-0000-0000-0000-000000000000'::uuid), user_id) where ended_at is null;
create index if not exists permit_approvers_site on permit_approvers (site_id) where ended_at is null;

-- Whether this permit needs the line approval, fixed when it is submitted (so naming approvers later does not change
-- a permit that is already with the safety officer).
alter table work_permits add column if not exists line_approval boolean not null default false;
alter table work_permits add column if not exists department_id uuid references departments(id);
