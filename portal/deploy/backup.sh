#!/usr/bin/env bash
# SafeWorks backup: the database and the photo files, into /var/backups/safeworks (kept 7 days).
#   sudo bash portal/deploy/backup.sh
# Settings: BACKUP_DIR (default /var/backups/safeworks), BACKUP_KEEP_DAYS (default 7),
#           BACKUP_KEYS_DIR (default /var/backups/safeworks-keys).
# Exit code: 0 when all is well; 2 when the data was backed up but the last line carries a WARNING about the key (the
#            keys file could not be written, or the key does not open this server's own data).
#
# What it writes:
#   db-<time>.dump, photos-<time>.tar.gz   The data. Copy the newest pair off the server now and then (e.g. scp) so a
#                                          lost server does not mean lost data.
#   db-<time>.keyid                        Which key the encrypted values in that dump open with: an id, not the key.
#                                          Keep it beside its dump.
#   <keys folder>/keys-<key id>.env        The key itself and the other secrets stored data depends on. Written once
#                                          per key, in a folder of its own that only root can read, and never deleted
#                                          by this script. Copy it ONCE to a safe place that is NOT where the data
#                                          backups go (the company's password manager, or a sealed drive in the safe).
#                                          Phone numbers, second sign-in secrets, health records and who made an
#                                          anonymous report are encrypted inside the dump: without this file a backup
#                                          cannot be read on another server, and with it and a dump everything can.
set -euo pipefail

PORTAL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${BACKUP_DIR:-/var/backups/safeworks}"
KEYS_DEST="${BACKUP_KEYS_DIR:-/var/backups/safeworks-keys}"
KEEP="${BACKUP_KEEP_DAYS:-7}"
stamp="$(date -u +%Y%m%d-%H%M)"

mkdir -p "$DEST"
chmod 700 "$DEST"
cd "$PORTAL"

docker compose exec -T db pg_dump -U safeworks -d safeworks --format=custom > "$DEST/db-$stamp.dump.part"
mv "$DEST/db-$stamp.dump.part" "$DEST/db-$stamp.dump"

docker compose exec -T app tar -C /data/storage -czf - . > "$DEST/photos-$stamp.tar.gz.part"
mv "$DEST/photos-$stamp.tar.gz.part" "$DEST/photos-$stamp.tar.gz"

# The key: its id beside the dump, the key itself once in its own folder. The data backup above is already complete, so
# a problem here does not lose the night's backup and does not skip the tidy-up: it goes on the last line as a WARNING
# and the script ends with exit code 2.
warn=""
keyid="$(docker compose exec -T app python scripts/keycheck.py fingerprint 2>/dev/null | tr -d '[:space:]' || true)"
if [[ "$keyid" =~ ^[0-9a-f]{16}$ ]]; then
  printf '%s\n' "$keyid" > "$DEST/db-$stamp.keyid"
  note="key id $keyid"
  keys="$KEYS_DEST/keys-$keyid.env"
  if [ ! -s "$keys" ]; then
    if mkdir -p "$KEYS_DEST" && chmod 700 "$KEYS_DEST" \
        && ( umask 077; docker compose exec -T app python scripts/keycheck.py export > "$keys.part" ) \
        && [ -s "$keys.part" ] && mv "$keys.part" "$keys" && chmod 600 "$keys"; then
      note="$note; NEW KEYS FILE $keys: copy it once to a safe place away from the data backups"
    else
      rm -f "$keys.part" 2>/dev/null || true
      warn="the keys file could not be written to $KEYS_DEST: without it this backup cannot be read on another server"
    fi
  fi
  rc=0
  docker compose exec -T app python scripts/keycheck.py verify >/dev/null 2>&1 || rc=$?
  if [ "$rc" = 2 ]; then
    warn="${warn:+$warn; }the key on this server does not open every encrypted value in its own database (see: docker compose exec app python scripts/keycheck.py verify)"
  elif [ "$rc" != 0 ]; then
    warn="${warn:+$warn; }the key could not be tried on this server's data (see: docker compose exec app python scripts/keycheck.py verify)"
  fi
else
  note="no key id"
  warn="no key id written, the running app is older than this script: update it with install.sh"
fi

find "$DEST" -maxdepth 1 \( -name 'db-*.dump' -o -name 'db-*.keyid' -o -name 'photos-*.tar.gz' \) -mtime +"$KEEP" -delete
find "$DEST" -maxdepth 1 -name '*.part' -mmin +60 -delete

echo "$(date -u +%FT%TZ) backup ok: $DEST/db-$stamp.dump ($(du -h "$DEST/db-$stamp.dump" | cut -f1)), photos-$stamp.tar.gz ($(du -h "$DEST/photos-$stamp.tar.gz" | cut -f1)); $note${warn:+; WARNING: $warn}"
[ -z "$warn" ] || exit 2
