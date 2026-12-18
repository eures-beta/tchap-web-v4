# Copyright 2026 Eures Beta
# SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only

.DEFAULT_GOAL := help
NODE_DIR := $(dir $(firstword $(wildcard /opt/homebrew/opt/node@24/bin/node /usr/local/bin/node /usr/bin/node)))
export PATH := $(CURDIR)/.tmp/bin:$(NODE_DIR):$(PATH)
export COREPACK_HOME := $(CURDIR)/.tmp/corepack
export NX_DAEMON := false
export NX_NO_CLOUD := true
export NX_ISOLATE_PLUGINS := false
export CI := true
PNPM := $(NODE_DIR)node $(NODE_DIR)corepack pnpm@12.25.1

.PHONY: help web-dependencies web-test web-build web-test-standalone
help:
	@echo "web-dependencies  Install the pinned Tchap Web dependencies"
	@echo "web-test          Run the upstream Tchap test suite"
	@echo "web-test-standalone  Check standalone login and room settings after web-build"
	@echo "web-build         Build the Tchap Web client for Eures Beta"

web-dependencies:
	$(NODE_DIR)node -e 'if (process.versions.node.split(".")[0] !== "24") throw Error("Node 24 required")'
	mkdir -p .tmp/bin
	$(NODE_DIR)node $(NODE_DIR)corepack enable --install-directory .tmp/bin pnpm
	$(PNPM) install --frozen-lockfile --store-dir "$(CURDIR)/.tmp/store" --reporter=append-only

web-test:
	$(PNPM) --dir apps/web run test:unit:tchap --output-style=static

web-test-standalone:
	$(PNPM) --dir apps/web exec vitest run -c ./vitest.tchap.config.ts --project unit test/unit-tests/tchap/util/TchapUtils-test.ts

web-build:
	test ! -e apps/web/config.json || cmp apps/web/config.eures-beta.json apps/web/config.json
	cp apps/web/config.eures-beta.json apps/web/config.json
	CI_PACKAGE=true VERSION=4.25.1-rc1 $(PNPM) --dir apps/web run build
	cmp apps/web/config.eures-beta.json apps/web/webapp/config.json
	$(NODE_DIR)node deployment/site.mjs
