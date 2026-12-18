/*
Copyright 2026 Eures Beta
SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only
*/

import assert from "node:assert/strict";
import { access, constants, cp, mkdir, mkdtemp, readFile, writeFile } from "node:fs/promises";
import { join, relative } from "node:path";

// Work on a separate release tree. Nx owns the original build and its cache.
const source = "apps/web/webapp";
const config = JSON.parse(await readFile(join(source, "config.json"), "utf8"));
const server = config.default_server_config["m.homeserver"].base_url;
assert.equal(server, "https://tchap-fork-matrix.cleverapps.io");
assert.equal(config.tchap_standalone, true);
assert.equal(config.disable_custom_urls, true);
const policy = [
    "default-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "script-src 'self' 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self' data:",
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "frame-src 'self' blob:",
    "connect-src 'self' blob: " + server,
    "img-src 'self' blob: data: " + server,
    "media-src 'self' blob: data: " + server,
].join("; ");

const manifest = JSON.parse(await readFile(join(source, "manifest.json"), "utf8"));
manifest.name = manifest.short_name = config.brand;
delete manifest.related_applications;
delete manifest.prefer_related_applications;
const description = "Instance indépendante de Tchap hébergée par Eures Beta.";
const index = (await readFile(join(source, "index.html"), "utf8"))
    .replace(/<title>[^<]*<\/title>/, `<title>${config.brand}</title>`)
    .replace(/(<meta name="(?:apple-mobile-web-app-title|application-name)" content=")[^"]*/g, `$1${config.brand}`)
    .replace(/<meta name="description" content="[^"]*">/, `<meta name="description" content="${description}">`)
    .replace(/<meta property="og:image"[^>]+>/, "")
    .replace(/<meta http-equiv="Content-Security-Policy" content="[^"]*">/, `<meta http-equiv="Content-Security-Policy" content="${policy}">`);
assert.ok(index.includes(`<title>${config.brand}</title>`) && index.includes(description));
assert.ok(index.includes(policy));
assert.doesNotMatch(index, /\.gouv\.fr|connect-src \*|Administration française/);

const exclude = new Set([
    "index.html", "manifest.json", "apple-app-site-association", ".well-known",
    "mobile_guide", "welcome_mas.html", "jitsi.html", "jitsi_external_api.min.js",
]);
await mkdir(".tmp", { recursive: true });
const out = await mkdtemp(".tmp/tchap-web-");
await cp(source, out, {
    recursive: true,
    mode: constants.COPYFILE_FICLONE,
    filter: path => !exclude.has(relative(source, path)) && !path.endsWith(".map"),
});
await writeFile(join(out, "index.html"), index);
await writeFile(join(out, "manifest.json"), JSON.stringify(manifest, null, 4));
for (const item of ["apple-app-site-association", ".well-known/assetlinks.json", "welcome_mas.html"]) {
    await assert.rejects(access(join(out, item)), { code: "ENOENT" });
}
for (const item of [
    config.branding.auth_header_logo_url,
    config.branding.welcome_background_url,
    config.custom_translations_url,
    ...manifest.icons.map(icon => icon.src),
    ...Array.from(index.matchAll(/<script src="([^"]+)"/g), match => match[1]),
]) {
    await access(join(out, item));
}
console.log("Verified Eures Beta static site:", out);
