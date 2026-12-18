# Copyright 2026 Eures Beta
# SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only

import json
from pathlib import Path
import tempfile
import unittest

from synapse.config.homeserver import HomeServerConfig
from server import PRIVATE_DB_HOST, SERVER, configuration


def environment():
    return {
        "TCHAP_SERVER_SECRET": "01" * 32,
        "POSTGRESQL_ADDON_HOST": "db.example.invalid",
        "POSTGRESQL_ADDON_PORT": "5432",
        "POSTGRESQL_ADDON_DB": "tchap",
        "POSTGRESQL_ADDON_USER": "test",
        "POSTGRESQL_ADDON_PASSWORD": "fake: #password",
        "CELLAR_ADDON_HOST": "cellar-c2.services.clever-cloud.com",
        "CELLAR_ADDON_KEY_ID": "fake-id",
        "CELLAR_ADDON_KEY_SECRET": "fake-secret",
        "TCHAP_MEDIA_BUCKET": "example-media",
    }


class ServerTests(unittest.TestCase):
    def test_wireguard_database_uses_pinned_private_member(self):
        config = configuration({**environment(), "TCHAP_PRIVATE_POSTGRES": "1"})
        db = config["database"]["args"]
        self.assertEqual(db["host"], PRIVATE_DB_HOST)
        self.assertEqual(db["port"], 8080)
        self.assertEqual(db["sslmode"], "require")
        self.assertNotIn("sslrootcert", db)

    def test_synapse_reads_complete_settings(self):
        config = configuration(environment())
        with tempfile.TemporaryDirectory() as folder:
            config["media_store_path"] = folder
            parsed = HomeServerConfig()
            parsed.parse_config_dict(json.loads(json.dumps(config)), folder, folder)
            self.assertEqual(parsed.server.server_name, SERVER)
            self.assertFalse(parsed.registration.enable_registration)
            self.assertFalse(parsed.registration.allow_guest_access)
            self.assertIsNone(parsed.registration.registration_shared_secret)
            self.assertEqual(parsed.federation.federation_domain_whitelist, {})
            self.assertFalse(parsed.key.key_servers)
            self.assertTrue(parsed.room.encryption_enabled_by_default_for_room_presets)
            db = parsed.database.databases[0].config
            self.assertEqual(db["name"], "psycopg2")
            self.assertEqual(db["args"]["sslmode"], "verify-full")
            self.assertNotIn("allow_unsafe_locale", db)
            self.assertFalse(parsed.media.enable_local_media_storage)
            provider, settings, policy = parsed.media.media_storage_providers[0]
            self.assertEqual(provider.__name__, "S3StorageProviderBackend")
            self.assertTrue(policy.store_local)
            self.assertTrue(policy.store_synchronous)
            self.assertFalse(policy.store_remote)
            self.assertEqual(settings["bucket"], "example-media")
            self.assertEqual(
                settings["endpoint_url"],
                "https://" + environment()["CELLAR_ADDON_HOST"],
            )

    def test_secrets_are_stable_and_separated(self):
        env = environment()
        config = configuration(env)
        self.assertNotIn(env["TCHAP_SERVER_SECRET"], json.dumps(config))
        rotated = configuration({**env, "TCHAP_SERVER_SECRET": "02" * 32})
        names = ["macaroon_secret_key", "form_secret", "signing_key"]
        self.assertEqual(len({config[k].split()[-1] for k in names}), len(names))
        for key in names:
            self.assertEqual(config[key], configuration(env)[key])
            self.assertNotEqual(config[key], rotated[key])

    def test_missing_values_never_fall_back_to_local_defaults(self):
        for key in environment():
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                configuration({**environment(), key: ""})
        for key, value in [
            ("TCHAP_SERVER_SECRET", "weak"),
            ("TCHAP_MEDIA_BUCKET", "a/path"),
            ("CELLAR_ADDON_HOST", "cellar-c2.services.clever-cloud.com.evil.invalid"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                configuration({**environment(), key: value})

    def test_public_paths_match_client_without_admin_or_federation(self):
        config = configuration(environment())
        self.assertEqual(config["listeners"][0]["bind_addresses"], ["127.0.0.1"])
        self.assertEqual(config["listeners"][0]["resources"][0]["names"], ["client"])
        proxy = Path("nginx.conf").read_text()
        self.assertIn(f"proxy_set_header Host {SERVER};", proxy)
        self.assertNotIn("/_synapse/admin", proxy)
        self.assertNotIn("/_matrix/federation", proxy)
        self.assertIn("location / { return 404; }", proxy)
        client = json.loads(Path("../../apps/web/config.eures-beta.json").read_text())
        self.assertEqual(
            client["default_server_config"]["m.homeserver"]["base_url"] + "/",
            config["public_baseurl"],
        )
