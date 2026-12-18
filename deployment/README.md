<!-- Copyright 2026 Eures Beta
SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only -->

# Tchap for Eures Beta

This branch is an independent deployment candidate based on [Tchap Web 4.25.1](https://github.com/tchapgouv/tchap-web-v4/releases/tag/tchap-4.25.1).
It retains the Tchap interface. It uses its own Matrix accounts, directory and keys.
It has no authorization to operate as the French government service. ProConnect,
federation with the national service, mobile push and the official Android app
are outside this configuration. Use the independent web client on mobile.

## Build and check

From the repository root with Node 24, Corepack and pnpm 12.25.1, run each step in order.

```bash
make web-dependencies
make web-build
make web-test-standalone
make web-test
```

Only publish the fresh directory printed by `web-build`. The unprocessed upstream
output still includes the official app associations and metadata. The build checks
the single homeserver, the browser policy and the branding assets. Compare any
failures from the full suite against the identical upstream tag and environment.

From `deployment/synapse` with Python 3.13, uv, libpq development files and PostgreSQL 17 tools on PATH, run the following.

```bash
make server-dependencies
make server-test
make server-smoke
```

The smoke checks run on loopback. A disposable cluster uses an isolated private
Unix socket. Tests create a fictional administrator, dump and restore into a
second database, then check login by email, admin privileges, disabled signup,
expired bootstrap credentials and encryption of a private room. The configuration
test uses the installed Synapse parser, including the S3 provider. It does not
exercise a remote storage service, production TLS or a browser.

## Deployment gates

1. Confirm ownership and exclusive control of both HTTPS names in the web config,
   backend and proxy before sending any credentials. Register a durable server
   name **before** creating any user. The Matrix server name forms part of every
   account and room ID. Changing the server name later requires migration.
2. Use a separate cloud organization. Keep independent operator access, billing
   checks, credentials, buckets, app connections and network rules. Give the
   static site no secrets. Only Synapse gets the two dedicated add-ons.
   Require HTTPS on the edge. Restrict PostgreSQL connections to the app and
   the controlled maintenance path. Confirm the price before provisioning.
3. Create an empty UTF-8 PostgreSQL database with both locale settings equal to
   `C`. Verify TLS hostname and CA validation. Use a private Cellar bucket.
   Confirm that unauthenticated list and object reads are denied. Test encrypted
   uploads and successful downloads after a restart. Confirm actual memory
   usage and available connections before inviting a second person.
4. Build the Linux image using only the `deployment/synapse` context. It uses
   port 8080, proxies only selected paths and keeps Synapse on loopback.
   Check the provider's runtime variables for PostgreSQL and Cellar against
   `server.py`. Supply `TCHAP_MEDIA_BUCKET` and an independent 32-byte random
   `TCHAP_SERVER_SECRET` encoded in hex. Store the key in the operator vault.
   It derives the signing, macaroon and form keys. Never replace it on restart.
5. For initial setup only, run the image once in isolated job mode with the
   server entry point's `--initialize` argument, with no public listener and
   no other process using the database. Feed a single JSON object with fields
   `name`, `email` and `password` through a secure pipe from the vault. Verify
   email ownership out of band. Never put credentials in the command, logs or
   image. On partial failure inspect the account first. The operation never
   resets an existing account. The registration secret is process-local.
6. Start the regular service without arguments. Verify HTTPS, health, discovery
   and login. Public requests to the admin and federation endpoints must fail.
   Verify the login destination and absence of external directory calls in the
   browser. Check encrypted room creation, message exchange, logout and key
   recovery on two devices. Keep real conversations off the service until those
   checks and a production-like restore pass.

## Backup and recovery

Back up PostgreSQL and all Cellar objects together at a consistent point with
writes paused. Store encrypted copies separately from the service. Record the
source SHA, dependency lock, server name, database version and a checksummed
object inventory. Protect the vault copy of the server key separately.
An S3 storage provider alone does not provide an independent backup.
End-to-end room keys also require user recovery keys or verified devices.

Rehearse in an isolated environment with external traffic disabled. Use a new
database and private copy of the bucket. Restore the matching server key and
server name, verify counts and object checksums, then test login and retrieval
of a known encrypted message and attachment from a test device. Keep the old
deployment stopped during any real cutover. Roll back to matching code, data,
objects and keys together if validation fails. Never run two writers.
