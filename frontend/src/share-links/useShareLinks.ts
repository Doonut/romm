import { computed, shallowRef } from "vue";
import storeAuth from "@/stores/auth";
import type { SimpleRom } from "@/stores/roms";

interface ShareRequest {
  rom: SimpleRom;
  /** Create a link right away, rather than only list the ones there are. */
  create: boolean;
}

/** What `ShareLinkDialog` was last asked to show. A new object every time, so asking for the
 *  same game again opens it again. */
export const shareRequest = shallowRef<ShareRequest | null>(null);

/** What the signed-in user can do about sharing one game. */
export function useShareLinks(getRom: () => SimpleRom | null) {
  const auth = storeAuth();

  const canShare = computed(
    () =>
      Boolean(getRom()?.has_file_on_disk) &&
      auth.scopes.includes("roms.read") &&
      auth.scopes.includes("roms.user.write"),
  );

  function open(create: boolean) {
    const rom = getRom();
    if (rom) shareRequest.value = { rom, create };
  }

  return {
    canShare,
    share: () => open(true),
    manage: () => open(false),
  };
}
