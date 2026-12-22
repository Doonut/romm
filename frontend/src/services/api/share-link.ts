import type {
  ShareLinkCreatePayload,
  ShareLinkCreateSchema,
  ShareLinkSchema,
} from "@/__generated__";
import api from "@/services/api";

async function createShareLink(romId: number, payload: ShareLinkCreatePayload) {
  return api.post<ShareLinkCreateSchema>(`/roms/${romId}/share-links`, payload);
}

async function fetchShareLinks(romId: number) {
  return api.get<ShareLinkSchema[]>(`/roms/${romId}/share-links`);
}

async function revokeShareLink(romId: number, shareLinkId: number) {
  return api.delete(`/roms/${romId}/share-links/${shareLinkId}`);
}

export default { createShareLink, fetchShareLinks, revokeShareLink };
