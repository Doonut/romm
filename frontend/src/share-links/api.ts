// The types are written by hand: `src/__generated__` is RomM's, and regenerating it here
// would conflict with every release.
import api from "@/services/api";

export interface ShareLink {
  id: number;
  rom_id: number;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
}

export interface CreatedShareLink extends ShareLink {
  token: string;
  /** Null when the server doesn't know its own public address. */
  url: string | null;
}

async function createShareLink(romId: number, expiresInDays: number | null) {
  return api.post<CreatedShareLink>("/share-links", {
    rom_id: romId,
    expires_in_days: expiresInDays,
  });
}

async function fetchShareLinks(romId: number) {
  return api.get<ShareLink[]>("/share-links", { params: { rom_id: romId } });
}

async function revokeShareLink(id: number) {
  return api.delete(`/share-links/${id}`);
}

export default { createShareLink, fetchShareLinks, revokeShareLink };
