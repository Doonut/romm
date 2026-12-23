// RomM's own components show ours through one line each. These tests go through those
// components, so a release that loses one of the lines fails here.
import { shallowMount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import GlobalDialogs from "@/components/Dialogs/GlobalDialogs.vue";
import GameActions from "@/components/GameActions/GameActions.vue";
import GameActionsList from "@/components/GameActions/GameActionsList.vue";
import { loadLocale } from "@/locales";
import storeAuth from "@/stores/auth";
import type { SimpleRom } from "@/stores/roms";
import { describeAuditEvent } from "@/utils/auditEvents";
import { makeAuditEvent } from "@/utils/auditEvents.fixtures";
import { romFixture } from "@/utils/rom.fixtures";
import { userFixture } from "@/utils/user.fixtures";
import ShareLinkDialog from "./ShareLinkDialog.vue";
import { shareRequest } from "./useShareLinks";

vi.mock("vue-i18n");
// Allows every action of RomM's, so that only ours depends on the user and the game.
vi.mock("@/composables/useGameActions", () => ({
  useGameActions: () =>
    new Proxy({}, { get: () => Object.assign(vi.fn(), { value: true }) }),
}));

const ROM = romFixture({ id: 7, has_file_on_disk: true });

function signIn(...scopes: string[]) {
  storeAuth().setCurrentUser(userFixture({ oauth_scopes: scopes }));
}

function mountRow(rom: SimpleRom) {
  return shallowMount(GameActions, {
    props: { rom },
    global: { stubs: { ShareLinkButton: false } },
  }).findAll("button");
}

function mountMenu(rom: SimpleRom | null) {
  const wrapper = shallowMount(GameActionsList, {
    props: { rom },
    global: {
      stubs: {
        ShareLinkMenuItems: false,
        RMenuItem: {
          props: { label: { type: String, default: "" } },
          template: "<li>{{ label }}</li>",
        },
      },
    },
  });
  const items = wrapper
    .findAll("li")
    .filter((item) => item.text().startsWith("share-link."));
  return { wrapper, items };
}

beforeEach(() => {
  shareRequest.value = null;
  signIn("roms.read", "roms.user.write");
});

describe("the action row on a game's page", () => {
  it("has a button that creates a link", async () => {
    const [button, ...others] = mountRow(ROM);

    expect(others).toEqual([]);
    expect(button?.attributes("aria-label")).toBe("share-link.share");
    // Without this class, a gamepad can't reach it.
    expect(button?.classes()).toContain("r-game-btn");

    await button?.trigger("click");
    expect(shareRequest.value).toEqual({ rom: ROM, create: true });
  });

  it("has none when the game has no file", () => {
    expect(mountRow(romFixture({ id: 7, has_file_on_disk: false }))).toEqual(
      [],
    );
  });

  it.each(["roms.read", "roms.user.write"])(
    "has none for a user with only the %s scope",
    (scope) => {
      signIn(scope);

      expect(mountRow(ROM)).toEqual([]);
    },
  );
});

describe("a game's menu", () => {
  it.each([
    ["share-link.share", true],
    ["share-link.manage", false],
  ])("offers %s and closes", async (label, create) => {
    const { wrapper, items } = mountMenu(ROM);

    await items.find((item) => item.text() === label)?.trigger("click");

    expect(shareRequest.value).toEqual({ rom: ROM, create });
    expect(wrapper.emitted("close")).toHaveLength(1);
  });

  it("offers neither without a game, or without the permission", () => {
    expect(mountMenu(null).items).toEqual([]);

    signIn("roms.read");
    expect(mountMenu(ROM).items).toEqual([]);
  });
});

it("the dialog is one of the app's dialogs", () => {
  const wrapper = shallowMount(GlobalDialogs);

  expect(wrapper.findComponent(ShareLinkDialog).exists()).toBe(true);
});

it("the audit log words both events", async () => {
  await loadLocale("en_US");

  const titles = ["share_link.create", "share_link.revoke"].map(
    (action) =>
      describeAuditEvent(makeAuditEvent({ action, target_name: "Metroid" }))
        .title,
  );

  expect(titles).toEqual([
    "Created a share link to Metroid",
    "Revoked a share link to Metroid",
  ]);
});
