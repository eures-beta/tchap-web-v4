/*
Copyright 2026 DINUM / Tchap
SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only
*/

// @vitest-environment happy-dom

import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import SdkConfig, { type ConfigOptions } from "~tchap-web/src/SdkConfig";
import TchapUtils from "~tchap-web/src/tchap/util/TchapUtils";
import ExternalAccountHandler from "~tchap-web/src/tchap/ext/ExternalAccountHandler";
import { type MatrixClient } from "matrix-js-sdk/src/matrix";
import standalone from "../../../../config.eures-beta.json";

describe("TchapUtils.fetchHomeserverForEmail", () => {
    const homeserverList = [
        { base_url: "https://matrix.dev01.tchap.incubateur.net", server_name: "Agents 1" },
        { base_url: "https://matrix.dev02.tchap.incubateur.net", server_name: "Agents 2" },
        { base_url: "https://matrix.ext01.tchap.incubateur.net", server_name: "Externes" },
    ];
    const email = "user@example.org";

    beforeAll(() => {
        SdkConfig.reset(); // in case other tests didn't clean up
        // mock SdkConfig.get("homeserver_list")
        SdkConfig.put({ homeserver_list: homeserverList } as unknown as ConfigOptions);
        // Keep the homeserver list order deterministic
        vi.spyOn(Math, "random").mockReturnValue(0.9999);
    });

    const okResponse = (hs: string): Response =>
        ({
            ok: true,
            json: async () => ({ hs }),
        }) as unknown as Response;

    it("returns the homeserver of the first successful response", async () => {
        const fetchSpy = vi.spyOn(global, "fetch").mockResolvedValue(okResponse("dev01.tchap.incubateur.net"));

        const result = await TchapUtils.fetchHomeserverForEmail(email);

        expect(result).toEqual({
            base_url: "https://matrix.dev01.tchap.incubateur.net",
            server_name: "Agents 1",
        });
        expect(fetchSpy).toHaveBeenCalledTimes(1);
        expect(fetchSpy).toHaveBeenCalledWith(
            "https://matrix.dev01.tchap.incubateur.net/_matrix/identity/api/v1/info?medium=email&address=" + email,
        );
    });

    it("retries on a different homeserver when the first request fails", async () => {
        const fetchSpy = vi.spyOn(global, "fetch").mockImplementation(async (url) => {
            if ((url as string).startsWith("https://matrix.dev01")) {
                throw new Error("network error");
            }
            return okResponse("dev02.tchap.incubateur.net");
        });

        const result = await TchapUtils.fetchHomeserverForEmail(email);

        expect(result).toEqual({
            base_url: "https://matrix.dev02.tchap.incubateur.net",
            server_name: "Agents 2",
        });
        expect(fetchSpy).toHaveBeenCalledTimes(2);
    });

    it("retries on the next homeserver when the response is not ok", async () => {
        const fetchSpy = vi.spyOn(global, "fetch").mockImplementation(async (url) => {
            if ((url as string).startsWith("https://matrix.dev01")) {
                return { ok: false, status: 500 } as Response;
            }
            return okResponse("dev02.tchap.incubateur.net");
        });

        const result = await TchapUtils.fetchHomeserverForEmail(email);

        expect(result).toEqual({
            base_url: "https://matrix.dev02.tchap.incubateur.net",
            server_name: "Agents 2",
        });
        expect(fetchSpy).toHaveBeenCalledTimes(2);
    });

    it("returns undefined when every homeserver of the list fails", async () => {
        const fetchSpy = vi.spyOn(global, "fetch").mockRejectedValue(new Error("network error"));

        const result = await TchapUtils.fetchHomeserverForEmail(email);

        expect(result).toBeUndefined();
        // every homeserver was tried exactly once
        expect(fetchSpy).toHaveBeenCalledTimes(homeserverList.length);
    });
});

describe("Tchap standalone", () => {
    const homeserver = standalone.default_server_config["m.homeserver"];

    beforeAll(() => {
        SdkConfig.reset();
        SdkConfig.put(standalone as unknown as ConfigOptions);
    });

    afterAll(() => {
        SdkConfig.reset();
        vi.restoreAllMocks();
    });

    it("uses the configured server without disclosing the email to the directory", async () => {
        const fetchSpy = vi.spyOn(global, "fetch").mockRejectedValue(new Error("unexpected lookup"));
        fetchSpy.mockClear();
        expect(await TchapUtils.fetchHomeserverForEmail("someone@example.org")).toEqual(homeserver);
        expect(fetchSpy).not.toHaveBeenCalled();
        expect(standalone.homeserver_list.map((server) => server.base_url)).toEqual([homeserver.base_url]);
    });

    it("rejects a missing or substituted homeserver before submitting credentials", async () => {
        const other = { ...homeserver, base_url: "https://other.invalid" };
        await expect(TchapUtils.makeValidatedServerConfig(homeserver)).rejects.toThrow("standalone server");
        SdkConfig.add({ validated_server_config: { hsUrl: other.base_url } } as ConfigOptions);
        await expect(TchapUtils.makeValidatedServerConfig(other)).rejects.toThrow("standalone server");
        SdkConfig.add({ validated_server_config: { hsUrl: homeserver.base_url } } as ConfigOptions);
        await expect(TchapUtils.makeValidatedServerConfig(other)).rejects.toThrow("standalone server");
        expect((await TchapUtils.makeValidatedServerConfig(homeserver)).hsUrl).toBe(homeserver.base_url);
    });

    it("accepts local members without an external homeserver and keeps forums local", () => {
        const client = { getDomain: () => homeserver.server_name } as MatrixClient;
        expect(ExternalAccountHandler.isUserExternal(client)).toBe(false);
        expect(TchapUtils.toFriendlyServerName(homeserver.server_name)).toBe("Eures Beta");
        expect(TchapUtils.getRoomFederationOptions()).toEqual({
            showForumFederationSwitch: false,
            forumFederationSwitchDefaultValue: false,
        });
    });
});
