import type { AuditEventSchema } from "@/__generated__";
import i18n from "@/locales";
import type { AuditEventView } from "@/utils/auditEvents";

type Describer = (
  event: AuditEventSchema,
  target: string,
) => Omit<AuditEventView, "to" | "tone">;

function describer(icon: string, key: string): Describer {
  return (_event, target) => ({
    icon,
    title: i18n.global.t(key, { target }),
    detail: null,
  });
}

/** How the audit log words this fork's own events. */
export const shareLinkDescribers: Record<string, Describer> = {
  "share_link.create": describer(
    "mdi-link-variant-plus",
    "share-link.action-create",
  ),
  "share_link.revoke": describer(
    "mdi-link-variant-off",
    "share-link.action-revoke",
  ),
};
