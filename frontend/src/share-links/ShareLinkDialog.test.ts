import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ref } from "vue";
import { romFixture } from "@/utils/rom.fixtures";
import ShareLinkDialog from "./ShareLinkDialog.vue";
import type { CreatedShareLink, ShareLink } from "./api";
import { shareRequest } from "./useShareLinks";

const {
  createShareLink,
  fetchShareLinks,
  revokeShareLink,
  confirm,
  copy,
  success,
  error,
} = vi.hoisted(() => ({
  createShareLink: vi.fn(),
  fetchShareLinks: vi.fn(),
  revokeShareLink: vi.fn(),
  confirm: vi.fn(),
  copy: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));

vi.mock("vue-i18n");
vi.mock("./api", () => ({
  default: { createShareLink, fetchShareLinks, revokeShareLink },
}));
vi.mock("@/composables/useBreakpoint", () => ({
  useBreakpoint: () => ({ mdAndUp: ref(true) }),
}));
vi.mock("@/composables/useClipboard", () => ({
  useClipboard: () => ({ isSupported: true, copy }),
}));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));
vi.mock("@/composables/useSnackbar", () => ({
  useSnackbar: () => ({ success, error }),
}));

const ROM = romFixture({ id: 7, name: "Zelda", fs_name: "zelda.zip" });
const URL = `${window.location.origin}/api/share/s3cret`;

function link(overrides: Partial<ShareLink> = {}): ShareLink {
  return {
    id: 1,
    rom_id: ROM.id,
    created_at: "2026-01-01T00:00:00Z",
    expires_at: null,
    last_used_at: null,
    ...overrides,
  };
}

function createdLink(
  overrides: Partial<CreatedShareLink> = {},
): CreatedShareLink {
  return { ...link(), token: "s3cret", url: null, ...overrides };
}

function mountDialog(): VueWrapper {
  return mount(ShareLinkDialog, {
    global: {
      stubs: {
        RDialog: {
          props: { modelValue: { type: Boolean, default: false } },
          template: `<div v-if="modelValue"><slot name="content" /></div>`,
        },
        RButton: {
          props: {
            icon: { type: String, default: "" },
            prependIcon: { type: String, default: "" },
          },
          template: `<button :data-icon="icon || prependIcon"><slot /></button>`,
        },
        RSelect: {
          props: {
            modelValue: { type: Number, required: true },
            items: { type: Array, required: true },
          },
          emits: ["update:modelValue"],
          template: `<select :value="modelValue"
            @change="$emit('update:modelValue', Number($event.target.value))">
            <option v-for="i in items" :key="i.value" :value="i.value" />
          </select>`,
        },
        REmptyState: {
          props: {
            title: { type: String, default: "" },
            hint: { type: String, default: "" },
          },
          template: `<div data-test-empty>{{ title }} {{ hint }}<slot name="actions" /></div>`,
        },
        RSpinner: true,
      },
    },
  });
}

async function open(create: boolean): Promise<VueWrapper> {
  const wrapper = mountDialog();
  shareRequest.value = { rom: ROM, create };
  await flushPromises();
  return wrapper;
}

async function click(wrapper: VueWrapper, icon: string) {
  await wrapper.get(`button[data-icon="${icon}"]`).trigger("click");
  await flushPromises();
}

describe("ShareLinkDialog", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    shareRequest.value = null;
    createShareLink.mockResolvedValue({ data: createdLink() });
    fetchShareLinks.mockResolvedValue({ data: [link()] });
    revokeShareLink.mockResolvedValue({ data: null });
    confirm.mockResolvedValue(true);
    copy.mockResolvedValue(true);
  });

  it("creates a link as it opens, then shows and copies its URL", async () => {
    const wrapper = await open(true);

    expect(createShareLink).toHaveBeenCalledExactlyOnceWith(ROM.id, null);
    expect(wrapper.get("code").text()).toBe(URL);
    expect(copy).toHaveBeenCalledWith(URL, expect.anything());
    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("shows the server's own URL when it has a public address", async () => {
    const url = "https://romm.example.com/api/share/s3cret";
    createShareLink.mockResolvedValue({ data: createdLink({ url }) });

    const wrapper = await open(true);

    expect(wrapper.get("code").text()).toBe(url);
  });

  it("only lists the links when opened to manage them", async () => {
    const wrapper = await open(false);

    expect(createShareLink).not.toHaveBeenCalled();
    expect(wrapper.find("code").exists()).toBe(false);
    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("opens again for the same game", async () => {
    const wrapper = await open(true);

    shareRequest.value = { rom: ROM, create: true };
    await flushPromises();

    expect(createShareLink).toHaveBeenCalledTimes(2);
    expect(wrapper.get("code").text()).toBe(URL);
  });

  it("creates another link with the picked expiry", async () => {
    const wrapper = await open(false);

    await wrapper.get("select").setValue("7");
    await click(wrapper, "mdi-link-variant-plus");

    expect(createShareLink).toHaveBeenCalledExactlyOnceWith(ROM.id, 7);
  });

  it("reports a failed create and still lists the links to revoke", async () => {
    createShareLink.mockRejectedValue(new Error("limit reached"));

    const wrapper = await open(true);

    expect(error).toHaveBeenCalledOnce();
    expect(wrapper.find("code").exists()).toBe(false);
    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("revokes a link once confirmed, and drops its URL", async () => {
    const wrapper = await open(true);

    await click(wrapper, "mdi-link-variant-off");

    expect(confirm).toHaveBeenCalledWith(
      expect.objectContaining({ tone: "danger" }),
    );
    expect(revokeShareLink).toHaveBeenCalledExactlyOnceWith(1);
    expect(wrapper.find("li").exists()).toBe(false);
    expect(wrapper.find("code").exists()).toBe(false);
    expect(success).toHaveBeenCalledWith(
      "share-link.revoked",
      expect.anything(),
    );
  });

  it("keeps the link when the revoke is dismissed", async () => {
    confirm.mockResolvedValue(false);
    const wrapper = await open(false);

    await click(wrapper, "mdi-link-variant-off");

    expect(revokeShareLink).not.toHaveBeenCalled();
    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("keeps the link when the revoke fails", async () => {
    revokeShareLink.mockRejectedValue(new Error("offline"));
    const wrapper = await open(false);

    await click(wrapper, "mdi-link-variant-off");

    expect(error).toHaveBeenCalledOnce();
    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("offers a retry when the links don't load", async () => {
    fetchShareLinks.mockRejectedValueOnce(new Error("offline"));
    const wrapper = await open(false);
    expect(wrapper.get("[data-test-empty]").text()).toContain(
      "share-link.load-failed",
    );

    await click(wrapper, "mdi-refresh");

    expect(wrapper.findAll("li")).toHaveLength(1);
  });

  it("drops a link created for a game that is no longer open", async () => {
    let resolve!: (value: { data: CreatedShareLink }) => void;
    createShareLink.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const wrapper = await open(true);

    shareRequest.value = { rom: romFixture({ id: 8 }), create: false };
    await flushPromises();
    resolve({ data: createdLink() });
    await flushPromises();

    expect(wrapper.find("code").exists()).toBe(false);
    expect(copy).not.toHaveBeenCalled();
    expect(fetchShareLinks).toHaveBeenCalledExactlyOnceWith(8);
  });
});
