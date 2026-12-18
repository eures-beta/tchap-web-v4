# Copyright 2026 Eures Beta
# SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only

"""Exercise an isolated Synapse with synthetic data, no production connectivity."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from bootstrap import create_admin, request, wait_for_synapse
from server import configuration, stop
from test_server import environment


@contextmanager
def local_synapse(folder, db, shared_secret=None):
    config = configuration(environment())
    config.update(
        server_name="chat.invalid",
        public_baseurl="https://chat.invalid/",
        database=db,
        media_store_path=str(folder / "media"),
        media_storage_providers=[],
        enable_local_media_storage=True,
    )
    if shared_secret:
        config["registration_shared_secret"] = shared_secret
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config["listeners"][0]["port"] = port
    path = folder / "test.json"
    path.write_text(json.dumps(config))
    with (folder / "test.log").open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-B", "-m", "synapse.app.homeserver", "-c", str(path)],
            cwd=folder,
            env={"PATH": os.environ["PATH"], "HOME": str(folder)},
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            wait_for_synapse(proc, port)
            yield port
        except RuntimeError:
            if proc.poll() is not None:
                # The test server only ever processes fictional values.
                print((folder / "test.log").read_text()[-950:])
            raise
        finally:
            stop(proc)


@contextmanager
def temporary_postgres(folder):
    # Keep the Unix socket path short on macOS. Database and dump stay on the workspace volume.
    with tempfile.TemporaryDirectory() as sockets:
        cluster = folder / "pg"
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(folder),
            "PGHOST": sockets,
            "PGUSER": "fixture",
            "PGPORT": "5432",
            "LC_ALL": "C",
        }

        def run(*cmd):
            subprocess.run(
                cmd, check=True, env=env, cwd=folder, stdout=subprocess.DEVNULL
            )

        run(
            "initdb",
            "-D",
            cluster,
            "--username=fixture",
            "--locale=C",
            "--encoding=UTF8",
            "--auth-host=reject",
            "--auth-local=trust",
        )
        with (folder / "postgres.log").open("w") as log:
            process = subprocess.Popen(
                ["postgres", "-D", cluster, "-k", sockets, "-h", "", "-p", "5432"],
                cwd=folder,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError(
                            "The isolated PostgreSQL server did not start"
                        )
                    if (
                        subprocess.run(
                            ["pg_isready", "-q", "-d", "postgres"], env=env
                        ).returncode
                        == 0
                    ):
                        break
                    time.sleep(0.1)
                else:
                    raise TimeoutError(
                        "The isolated PostgreSQL server did not become ready"
                    )
                run("createdb", "original")
                run("createdb", "restored")
                yield sockets, run
            finally:
                stop(process)


class RestoreTests(unittest.TestCase):
    def test_sqlite(self):
        with tempfile.TemporaryDirectory(dir="../../.tmp") as directory:
            folder = Path(directory).resolve()
            original = folder / "original.db"
            restored = folder / "restored.db"

            def backup():
                with sqlite3.connect(original) as src, sqlite3.connect(restored) as dst:
                    src.backup(dst)
                src.close()
                dst.close()

            def db(path):
                return {"name": "sqlite3", "args": {"database": str(path)}}

            self.exercise_restore(folder, db(original), db(restored), backup)

    @unittest.skipUnless(
        os.environ.get("TEST_POSTGRES") == "1", "requires PostgreSQL binaries"
    )
    def test_postgres(self):
        with tempfile.TemporaryDirectory(dir="../../.tmp") as directory:
            folder = Path(directory).resolve()
            with temporary_postgres(folder) as (sockets, run):

                def db(name):
                    return {
                        "name": "psycopg2",
                        "args": {
                            "user": "fixture",
                            "database": name,
                            "host": sockets,
                            "port": 5432,
                            "cp_min": 1,
                            "cp_max": 4,
                        },
                    }

                def backup():
                    run("pg_dump", "--format=custom", "--file=fixture.dump", "original")
                    run(
                        "pg_restore",
                        "--exit-on-error",
                        "--dbname=restored",
                        "fixture.dump",
                    )

                self.exercise_restore(folder, db("original"), db("restored"), backup)

    def exercise_restore(self, folder, original, restored, backup):
        password = secrets.token_hex(18)
        secret = secrets.token_hex(32)
        email = "test@example.invalid"
        with local_synapse(folder, original, secret) as port:
            create_admin(port, "chat.invalid", secret, "owner", email, password)
            create_admin(port, "chat.invalid", secret, "owner", email, password)
        backup()
        with local_synapse(folder, restored) as port:
            # Synapse issues a nonce even when registration is disabled.
            # The signed POST using the original secret must now fail.
            with self.assertRaisesRegex(RuntimeError, r"HTTP 400"):
                create_admin(port, "chat.invalid", secret, "other", email, password)
            with self.assertRaisesRegex(RuntimeError, r"HTTP 403"):
                request(
                    port,
                    "POST",
                    "/_matrix/client/v3/register",
                    {"username": "other"},
                )
            login = request(
                port,
                "POST",
                "/_matrix/client/v3/login",
                {
                    "type": "m.login.password",
                    "identifier": {
                        "type": "m.id.thirdparty",
                        "medium": "email",
                        "address": email,
                    },
                    "password": password,
                },
            )
            self.assertEqual(login["user_id"], "@owner:chat.invalid")
            token = login["access_token"]
            version = request(
                port, "GET", "/_synapse/admin/v1/server_version", token=token
            )
            self.assertIn("server_version", version)
            room = request(
                port,
                "POST",
                "/_matrix/client/v3/createRoom",
                {"preset": "private_chat"},
                token,
            )
            room_id = room["room_id"]
            encryption = request(
                port,
                "GET",
                f"/_matrix/client/v3/rooms/{room_id}/state/m.room.encryption",
                token=token,
            )
            self.assertEqual(encryption["algorithm"], "m.megolm.v1.aes-sha2")
            request(port, "POST", "/_matrix/client/v3/logout", {}, token)
