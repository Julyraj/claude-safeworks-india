#!/usr/bin/env bash
# Restore SafeWorks from a backup made by backup.sh – also the way to move to a new server:
# run install.sh on the new server (without --demo), copy the backup files and the keys file over, then:
#   sudo bash portal/deploy/restore.sh /path/db-YYYYMMDD-HHMM.dump [/path/photos-YYYYMMDD-HHMM.tar.gz] [--keys /path/keys-<key id>.env]
# This REPLACES everything in the SafeWorks database on this server.
#
# The key. Phone numbers, second sign-in secrets, QR reporter contacts, health records and who made an anonymous report
# are encrypted inside the database with FIELD_ENCRYPTION_KEY, so a backup opens only with the key of the server it was
# made on. backup.sh keeps that key in a keys file (default folder /var/backups/safeworks-keys). On the same server no
# keys file is needed. On another server give it with --keys: its values replace the ones in this server's settings
# file (the old file is kept beside it).
# The key is checked twice: before anything is replaced, against the .keyid file beside the dump; and after the
# restore, against the restored values themselves. If the key does not fit, the script stops and leaves SafeWorks
# stopped: an app started on the wrong key cannot read the stored values and adds new ones the right key cannot read.
#
# Exit codes: 0 restored and started; 1 nothing changed (usage, cancelled, or the key does not fit the backup);
#             3 restored, but the key does not open the data (app left stopped); 4 restored, key check could not run.
set -euo pipefail

PORTAL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${COMPOSE_ENV_FILES:-$PORTAL/.env}"   # the settings file Docker Compose reads for this stack
KEY_NAMES=" FIELD_ENCRYPTION_KEY FILE_SIGNING_SECRET IP_HASH_SALT VAPID_PUBLIC_KEY VAPID_PRIVATE_KEY VAPID_SUBJECT "
usage() { echo "Usage: $0 db-XXXX.dump [photos-XXXX.tar.gz] [--keys keys-XXXX.env]" >&2; exit 1; }

DUMP=""; PHOTOS=""; KEYS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --keys) [ $# -ge 2 ] || usage; KEYS="$2"; shift 2 ;;
    --keys=*) KEYS="${1#--keys=}"; shift ;;
    -*) usage ;;
    *) if [ -z "$DUMP" ]; then DUMP="$1"; elif [ -z "$PHOTOS" ]; then PHOTOS="$1"; else usage; fi; shift ;;
  esac
done
[ -f "$DUMP" ] || usage
[ -z "$PHOTOS" ] || [ -f "$PHOTOS" ] || { echo "Photo backup not found: $PHOTOS" >&2; exit 1; }
if [ -n "$KEYS" ]; then
  [ -f "$KEYS" ] || { echo "Keys file not found: $KEYS" >&2; exit 1; }
  grep -q '^FIELD_ENCRYPTION_KEY=.' "$KEYS" || { echo "This keys file has no FIELD_ENCRYPTION_KEY line: $KEYS" >&2; exit 1; }
  [ -f "$ENV_FILE" ] || { echo "No settings file at $ENV_FILE to put the keys into. Set the values of $KEYS where this server keeps its settings, then run this again without --keys." >&2; exit 1; }
fi

if [ "${RESTORE_YES:-}" != "1" ]; then
  read -r -p "This replaces ALL SafeWorks data on this server with the backup. Type YES to continue: " answer
  [ "$answer" = "YES" ] || { echo "Cancelled."; exit 1; }
fi

cd "$PORTAL"
keycheck() { docker compose run --rm -T --no-deps app python scripts/keycheck.py "$@"; }
key_lines() { # the NAME=value lines of the keys file that this script knows, one per line
  local line name
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"; name="${line%%=*}"
    case "$KEY_NAMES" in *" $name "*) printf '%s\n' "$line" ;; esac
  done < "$KEYS"
}
put_env() { # put_env NAME VALUE – replace or add a line in the settings file
  local tmp val="$2"
  case "$val" in
    *[!A-Za-z0-9_+/=:@.,-]*)
      case "$val" in *"'"*) echo "The value of $1 has a quote character in it: put it into $ENV_FILE by hand." >&2; return 1 ;; esac
      val="'$val'" ;;
  esac
  tmp="$(mktemp)"
  grep -v "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$val" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
}

# ---------------------------------------------------------------- 1. the key, before anything is replaced
case "$DUMP" in *.dump) side="${DUMP%.dump}.keyid" ;; *) side="$DUMP.keyid" ;; esac
want=""
[ ! -f "$side" ] || want="$(tr -d '[:space:]' < "$side")"
if [ -n "$KEYS" ]; then
  # the id of the key in the keys file, worked out by the app itself; this server's settings are not touched yet
  have="$(
    while IFS= read -r line; do export "$line"; done < <(key_lines)
    keycheck fingerprint 2>/dev/null | tr -d '[:space:]'
  )" || true
  holder="the keys file"
else
  have="$(keycheck fingerprint 2>/dev/null | tr -d '[:space:]')" || true
  holder="this server"
fi
[[ "$have" =~ ^[0-9a-f]{16}$ ]] || { echo "Could not read the key id of $holder. Build this SafeWorks version first (sudo bash portal/deploy/install.sh), then run this again. Nothing has been changed." >&2; exit 1; }
if [ -n "$want" ] && [ "$want" != "$have" ]; then
  echo >&2
  if [ -n "$KEYS" ]; then
    echo "This keys file does not belong to this backup: the backup was made with key $want, the keys file holds key $have." >&2
  else
    echo "This backup was made with another encryption key (key $want) than the one on this server (key $have)." >&2
    echo "Give the keys file of the server the backup came from (backup.sh keeps it as keys-$want.env in its keys folder):" >&2
    echo "  sudo bash $0 $DUMP ${PHOTOS:+$PHOTOS }--keys /path/keys-$want.env" >&2
  fi
  echo "Nothing has been changed." >&2
  exit 1
fi
[ -n "$want" ] || echo "This backup has no .keyid file beside it: the key is checked against the data after the restore."

# ---------------------------------------------------------------- 2. the keys file becomes this server's settings
if [ -n "$KEYS" ]; then
  kept="$ENV_FILE.before-restore-$(date -u +%Y%m%d-%H%M%S)"
  cp -p "$ENV_FILE" "$kept"
  chmod 600 "$kept"
  written=1
  while IFS= read -r line; do put_env "${line%%=*}" "${line#*=}" || { written=0; break; }; done < <(key_lines)
  if [ "$written" != 1 ]; then
    cat "$kept" > "$ENV_FILE"   # never leave the settings half changed: a server must not come up on a key that is not its data's
    echo "The settings file has been put back; nothing has been changed." >&2
    exit 1
  fi
  chmod 600 "$ENV_FILE"
  now="$(keycheck fingerprint 2>/dev/null | tr -d '[:space:]')" || true
  if [ "$now" != "$have" ]; then
    cat "$kept" > "$ENV_FILE"
    echo "The keys did not come out of $ENV_FILE the way they went in (key $have expected, $now read). The settings file has been put back; nothing has been changed. Put the values of $KEYS into it by hand and run this again without --keys." >&2
    exit 1
  fi
  echo "The keys from $KEYS are now in $ENV_FILE (the settings as they were: $kept)."
fi

# ---------------------------------------------------------------- 3. the data
echo "Stopping the app…"
docker compose stop app
echo "Restoring the database…"
docker compose exec -T db pg_restore -U safeworks -d safeworks --clean --if-exists --no-owner --exit-on-error < "$DUMP"
if [ -n "$PHOTOS" ]; then
  echo "Restoring photos…"
  docker compose run --rm -T --no-deps app sh -c 'tar -C /data/storage -xzf -' < "$PHOTOS"
fi

# ---------------------------------------------------------------- 4. the key again, against the restored values
echo "Checking that the key on this server opens the restored data…"
set +e
keycheck verify
rc=$?
set -e
if [ "$rc" -eq 2 ]; then
  cat >&2 <<MSG

STOPPED. The encryption key on this server does not open the data in this backup, so SafeWorks has been left stopped.
The database now holds the backup and nothing is lost. Restore again with the keys file of the server the backup came from:
  sudo bash $0 $DUMP ${PHOTOS:+$PHOTOS }--keys /path/keys-<key id>.env
Do not start the app before that: it could not read the stored phone numbers, second sign-in secrets, health records and
anonymous-report seals, and it would add new values that the right key cannot read.
MSG
  exit 3
elif [ "$rc" -ne 0 ]; then
  echo "The key check could not run (exit code $rc). The data is restored and SafeWorks has been left stopped. Run the check again (docker compose run --rm --no-deps app python scripts/keycheck.py verify) and start the app only when it says the key is ok (docker compose up -d app)." >&2
  exit 4
fi

echo "Starting the app…"
docker compose up -d --no-deps app
echo "Done. Sign in with the logins from the backed-up server."
