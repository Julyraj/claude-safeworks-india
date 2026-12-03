-- The company's own hierarchy (4 December 2026).
--
--   CEO                                   ceo                  every site, read-only
--   EHS Head                              hse_manager          every site, may act anywhere (existing role)
--   Head-office safety officer            ho_safety_officer    every site, read-only
--   Plant head / Project head             site_head            one site (existing role)
--   Department head / Site manager        department_head      one site; in the site group
--   Department in-charge / Site in-charge site_incharge        one site; in the site group
--   Safety officer of the site or plant   site_safety_officer  one site (existing role)
--
-- New enum values cannot be used in the transaction that adds them, so this file only adds them.
-- Everything that uses them is in 020.
alter type role_t add value if not exists 'site_incharge';
alter type role_t add value if not exists 'department_head';
alter type role_t add value if not exists 'ceo';
alter type role_t add value if not exists 'ho_safety_officer';
