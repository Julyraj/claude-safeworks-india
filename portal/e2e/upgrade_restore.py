"""Upgrade the 6caf9a3 demo, then restore its database and media into a second empty loopback database."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
BASE = "6caf9a38300304070915a79df7cfbf065e6ea5de"


def command(args, env, cwd=None):
    return subprocess.check_output(args, cwd=cwd, env=env, text=True).strip()


def check_record(repo, marker):
    sys.path.insert(0, str(Path(repo) / "portal/server"))
    from fastapi.testclient import TestClient
    from safeworks.app import app

    with TestClient(app) as client:
        r = client.post(
            "/api/v1/auth/login",
            json={"login": "SO-TN1", "password": os.environ["DEMO_PASSWORD"], "kind": "field"},
        )
        assert r.status_code == 200, r.text
        h = {"Authorization": "Bearer " + r.json()["token"]}
        r = client.get("/api/v1/observations/" + marker["id"], headers=h)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["caseNo"] == marker["case_no"]
        medium = next(m for m in d["media"] if m["id"] == marker["media_id"])
        file = client.get(medium["url"], headers=h)
        assert file.status_code == 200 and len(file.content) > 0
        sha = hashlib.sha256(file.content).hexdigest()
        return {"case": d["caseNo"], "id": d["id"], "sha256": sha, "bytes": len(file.content)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--baseline", required=True)
    p.add_argument("--driver", choices=["db", "disk"], default="db")
    args = p.parse_args()
    baseline = Path(args.baseline).resolve()
    if command(["git", "rev-parse", "HEAD"], os.environ, baseline) != BASE:
        raise SystemExit("Select the exact baseline checkout.")
    source = os.environ["UPGRADE_DATABASE_URL"]
    target = os.environ["RESTORE_DATABASE_URL"]

    def local(url):
        u = urlparse(url)
        return u.hostname in ("localhost", "127.0.0.1") and u.path not in (
            "",
            "/",
            "/postgres",
            "/template0",
            "/template1",
        )

    if not local(source) or not local(target) or urlparse(source).path == urlparse(target).path:
        raise SystemExit("Use two distinct empty loopback databases.")
    psql = lambda url, q: command(["psql", "-XAt", url, "-c", q], os.environ)
    for url in (source, target):
        if psql(url, "select count(*) from information_schema.tables where table_schema='public'") != "0":
            raise SystemExit("The test databases must be empty.")
    with tempfile.TemporaryDirectory() as root:
        work = Path(root)
        media = work / "files"
        env = {
            **os.environ,
            "DATABASE_URL": source,
            "STORAGE_DRIVER": args.driver,
            "STORAGE_DIR": str(media),
            "RUN_JOBS": "false",
            "SEED_ADMIN_PASSWORD": "Synthetic-Upgrade-Only-1",
            "DEMO_PASSWORD": "Synthetic-Upgrade-Only-2",
            "LOG_LEVEL": "warning",
        }
        command([sys.executable, "scripts/seed.py", "--demo"], env, baseline / "portal/server")
        old = psql(source, "select string_agg(name,',' order by name) from schema_migrations")
        marker = json.loads(
            psql(
                source,
                "select row_to_json(x) from (select o.id,o.case_no,m.id as media_id from observations o join sites s on s.id=o.site_id join media m on m.owner_id=o.id where s.code='TN1' and m.owner_type='observation' and m.upload_status in ('uploaded','verified') order by o.case_no,m.id limit 1) x",
            )
        )

        def retrieve(repo, environment):
            output = command(
                [sys.executable, __file__, "--record", str(repo), json.dumps(marker)], environment
            )
            return json.loads(output.splitlines()[-1])

        previous = retrieve(baseline, env)
        command(
            [
                sys.executable,
                "-c",
                "import asyncio;from safeworks.migrate import migrate;asyncio.run(migrate())",
            ],
            env,
            ROOT / "portal/server",
        )
        assert retrieve(ROOT, env) == previous
        command(["pg_dump", "-Fc", "-f", str(work / "db.dump"), source], env)
        restored_media = work / "restored-files"
        if args.driver == "disk":
            archive = shutil.make_archive(str(work / "photos"), "gztar", root_dir=media)
            shutil.unpack_archive(archive, restored_media)
        command(
            ["pg_restore", "--exit-on-error", "--no-owner", "--dbname", target, str(work / "db.dump")], env
        )
        result = retrieve(ROOT, {**env, "DATABASE_URL": target, "STORAGE_DIR": str(restored_media)})
        assert result == previous
        print(
            json.dumps(
                {
                    "result": "passed",
                    "storage": args.driver,
                    "baselineMigrations": old,
                    "latest": psql(target, "select max(name) from schema_migrations"),
                    **result,
                }
            )
        )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--record"]:
        print(json.dumps(check_record(sys.argv[2], json.loads(sys.argv[3]))))
    else:
        main()
