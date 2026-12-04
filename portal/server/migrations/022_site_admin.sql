-- Site administrators and a worker directory kept per site (owner request, 4 December 2026).
--
--   Main administrator    admin        every site and plant: creates them, sets the planned number of employees,
--                                      names the site administrators (existing role, granted for all sites)
--   Site administrator    site_admin   one site or plant: adds and edits its people, logins, roles, locations and
--                                      QR codes, and nothing at any other site
--
-- A person who works at three sites holds a role at each, and each is given by that site's administrator.
--
-- New enum values cannot be used in the transaction that adds them, so nothing below uses 'site_admin'.
alter type role_t add value if not exists 'site_admin';

-- The worker directory (people without a login) had no site. Each person is now listed under the sites they work at;
-- a person with a login is also listed under every site where the login holds a role. A person under no site is seen
-- by the all-sites roles only.
create table if not exists person_sites (
  person_id uuid not null references people(id) on delete cascade,
  site_id uuid not null references sites(id),
  added_by uuid,
  added_at timestamptz not null default now(),
  primary key (person_id, site_id)
);
create index if not exists person_sites_site on person_sites (site_id);
