# Copyright 2026 Eures Beta
# SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only

"""One-off first account setup over loopback, with the public proxy stopped."""

import hmac
from http.client import HTTPConnection
import json
import re
import time
from urllib.parse import quote


def request(port, method, path, body=None, token=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        connection.request(method, path, json.dumps(body) if body else None, headers)
        response = connection.getresponse()
        data = response.read()
        if response.status != 200:
            raise RuntimeError(
                f"Local Synapse refused {method} (HTTP {response.status})"
            )
        return json.loads(data)
    finally:
        connection.close()


def wait_for_synapse(child, port):
    for _ in range(120):
        if child.poll() is not None:
            raise RuntimeError("Synapse stopped before accepting connections")
        try:
            request(port, "GET", "/_matrix/client/versions")
            return
        except ConnectionRefusedError:
            time.sleep(0.5)
    raise TimeoutError("Local Synapse did not start")


def create_admin(port, domain, secret, name, email, password):
    if not re.fullmatch(r"[a-z][a-z0-9._-]{1,39}", name):
        raise ValueError("Invalid local account name")
    if len(password) < 20 or len(password.encode()) > 72 or "\0" in password:
        raise ValueError("Require a generated password of 20 to 72 bytes")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise ValueError("Invalid address")
    expected = f"@{name}:{domain}"
    try:
        # A previous attempt may have completed before the deployment restarted.
        result = request(
            port,
            "POST",
            "/_matrix/client/v3/login",
            {
                "type": "m.login.password",
                "identifier": {"type": "m.id.user", "user": expected},
                "password": password,
            },
        )
    except RuntimeError as error:
        if "(HTTP 403)" not in str(error):
            raise
        uri = "/_synapse/admin/v1/register"
        nonce = request(port, "GET", uri)["nonce"]
        # SHA-1 is required by Synapse's shared-secret registration protocol.
        message = "\0".join([nonce, name, password, "admin"])
        result = request(
            port,
            "POST",
            uri,
            {
                "nonce": nonce,
                "username": name,
                "password": password,
                "admin": True,
                "mac": hmac.digest(secret.encode(), message.encode(), "sha1").hex(),
            },
        )
    token = result["access_token"]
    try:
        if result["user_id"] != expected:
            raise RuntimeError("Unexpected Matrix account")
        path = "/_synapse/admin/v2/users/" + quote(expected, safe="")
        record = request(port, "GET", path, token=token)
        identity = {"medium": "email", "address": email}
        existing = {
            (entry["medium"], entry["address"]) for entry in record["threepids"]
        }
        if not record["admin"] or existing - {("email", email)}:
            raise RuntimeError("Unexpected initial profile")
        if ("email", email) not in existing:
            request(port, "PUT", path, {"threepids": [identity]}, token)
        after = request(port, "GET", path, token=token)
        if not after["admin"] or not any(
            t["medium"] == "email" and t["address"] == email for t in after["threepids"]
        ):
            raise RuntimeError("Admin email was not linked")
    finally:
        request(port, "POST", "/_matrix/client/v3/logout", {}, token)
