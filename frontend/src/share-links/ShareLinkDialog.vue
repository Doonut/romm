<script setup lang="ts">
// ShareLinkDialog: creates, lists and revokes the public download links the
// signed-in user holds on one game.
import { computed, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useBreakpoint } from "@/composables/useBreakpoint";
import { useClipboard } from "@/composables/useClipboard";
import { useConfirm } from "@/composables/useConfirm";
import { useFetchState } from "@/composables/useFetchState";
import { useIsAlive } from "@/composables/useIsAlive";
import { useSnackbar } from "@/composables/useSnackbar";
import { RButton, RDialog, REmptyState, RSelect, RSpinner } from "@/lib";
import shareLinkApi, { type ShareLink } from "@/share-links/api";
import { shareRequest } from "@/share-links/useShareLinks";
import type { SimpleRom } from "@/stores/roms";
import { formatTimestamp } from "@/utils";
import { errorMessage } from "@/utils/errorMessage";

defineOptions({ inheritAttrs: false });

const NEVER_EXPIRES = 0;

const { t, locale } = useI18n();
const { mdAndUp } = useBreakpoint();
const snackbar = useSnackbar();
const clipboard = useClipboard();
const confirm = useConfirm();
const alive = useIsAlive();

const show = ref(false);
const rom = shallowRef<SimpleRom | null>(null);
const expiresInDays = ref(NEVER_EXPIRES);
const creating = ref(false);
/** The link just made: only its create response carries the URL. */
const created = ref<{ id: number; url: string } | null>(null);
const revoking = ref(new Set<number>());

const {
  state: links,
  isLoading,
  error: loadError,
  execute: load,
} = useFetchState<ShareLink[], [number]>(
  (romId) => shareLinkApi.fetchShareLinks(romId).then(({ data }) => data),
  [],
  { immediate: false },
);

const expiryOptions = computed(() => [
  { title: t("share-link.never-expires"), value: NEVER_EXPIRES },
  { title: t("share-link.expiry-1d"), value: 1 },
  { title: t("share-link.expiry-7d"), value: 7 },
  { title: t("share-link.expiry-30d"), value: 30 },
]);

function isCurrent(romId: number): boolean {
  return alive.value && rom.value?.id === romId;
}

watch(shareRequest, (request) => {
  if (!request) return;
  const { rom: target, create } = request;
  rom.value = target;
  created.value = null;
  creating.value = false;
  links.value = [];
  expiresInDays.value = NEVER_EXPIRES;
  show.value = true;
  if (create) void createLink();
  else void load(target.id);
});

async function createLink() {
  const romId = rom.value?.id;
  if (romId === undefined || creating.value) return;
  creating.value = true;
  try {
    const { data } = await shareLinkApi.createShareLink(
      romId,
      expiresInDays.value || null,
    );
    if (!isCurrent(romId)) return;
    created.value = {
      id: data.id,
      url: data.url ?? `${window.location.origin}/api/share/${data.token}`,
    };
    // The browser may refuse a copy this long after the click, but the URL is on screen.
    void copyLink(() => {});
  } catch (error) {
    if (!isCurrent(romId)) return;
    snackbar.error(
      t("share-link.create-failed", { error: errorMessage(error) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    if (isCurrent(romId)) {
      creating.value = false;
      void load(romId);
    }
  }
}

async function copyLink(fallback?: () => void) {
  if (!created.value) return;
  await clipboard.copy(created.value.url, {
    successMessage: t("share-link.copied"),
    successIcon: "mdi-link-variant",
    errorMessage: t("share-link.cant-copy"),
    ...(fallback && { fallback }),
  });
}

async function revokeLink(link: ShareLink) {
  const ok = await confirm({
    title: t("share-link.revoke"),
    body: t("share-link.revoke-body"),
    confirmText: t("share-link.revoke"),
    tone: "danger",
  });
  if (!ok) return;
  revoking.value.add(link.id);
  try {
    await shareLinkApi.revokeShareLink(link.id);
    if (!alive.value) return;
    links.value = links.value.filter(({ id }) => id !== link.id);
    if (created.value?.id === link.id) created.value = null;
    snackbar.success(t("share-link.revoked"), { icon: "mdi-check-bold" });
  } catch (error) {
    if (!alive.value) return;
    snackbar.error(
      t("share-link.revoke-failed", { error: errorMessage(error) }),
      { icon: "mdi-close-circle" },
    );
  } finally {
    revoking.value.delete(link.id);
  }
}

function createdLabel(link: ShareLink): string {
  return t("share-link.created-at", {
    date: formatTimestamp(link.created_at, locale.value),
  });
}

function detailLabel(link: ShareLink): string {
  const expiry = link.expires_at
    ? t("share-link.expires-at", {
        date: formatTimestamp(link.expires_at, locale.value),
      })
    : t("share-link.never-expires");
  const lastUse = link.last_used_at
    ? t("share-link.last-used", {
        date: formatTimestamp(link.last_used_at, locale.value),
      })
    : t("share-link.never-used");
  return `${expiry} · ${lastUse}`;
}

function retry() {
  if (rom.value) void load(rom.value.id);
}

function closeDialog() {
  show.value = false;
  rom.value = null;
  created.value = null;
}
</script>

<template>
  <RDialog
    v-model="show"
    icon="mdi-link-variant"
    :width="mdAndUp ? 540 : '95vw'"
    @close="closeDialog"
  >
    <template #header>
      <div class="r-share-link__head">
        <span class="r-share-link__title">{{ t("share-link.share") }}</span>
        <span v-if="rom" class="r-share-link__subtitle">
          {{ rom.name ?? rom.fs_name }}
        </span>
      </div>
    </template>

    <template #content>
      <div class="r-share-link">
        <div v-if="created" class="r-share-link__box">
          <code>{{ created.url }}</code>
          <RButton
            class="r-share-link__action"
            variant="text"
            size="small"
            icon="mdi-content-copy"
            :aria-label="t('share-link.copy')"
            :title="t('share-link.copy')"
            @click="copyLink()"
          />
        </div>
        <p class="r-share-link__hint" role="status">
          {{ created ? t("share-link.hint") : "" }}
        </p>

        <div class="r-share-link__new">
          <RSelect
            v-model="expiresInDays"
            :items="expiryOptions"
            :label="t('share-link.expires-in')"
            prefix-label="stacked"
            variant="outlined"
            density="comfortable"
            hide-details
          />
          <RButton
            variant="flat"
            color="primary"
            prepend-icon="mdi-link-variant-plus"
            :loading="creating"
            @click="createLink"
          >
            {{ t("share-link.create") }}
          </RButton>
        </div>

        <REmptyState
          v-if="loadError"
          variant="boxed"
          size="small"
          icon="mdi-alert-circle-outline"
          :title="t('share-link.load-failed')"
          :hint="errorMessage(loadError)"
        >
          <template #actions>
            <RButton variant="flat" prepend-icon="mdi-refresh" @click="retry">
              {{ t("share-link.try-again") }}
            </RButton>
          </template>
        </REmptyState>
        <section v-else-if="links.length" class="r-share-link__active">
          <h2 class="r-share-link__label">{{ t("share-link.active") }}</h2>
          <ul class="r-share-link__list">
            <li v-for="link in links" :key="link.id" class="r-share-link__row">
              <div class="r-share-link__meta">
                <span>{{ createdLabel(link) }}</span>
                <span class="r-share-link__detail">{{
                  detailLabel(link)
                }}</span>
              </div>
              <RButton
                class="r-share-link__action"
                variant="text"
                size="small"
                color="danger"
                icon="mdi-link-variant-off"
                :loading="revoking.has(link.id)"
                :aria-label="`${t('share-link.revoke')}: ${createdLabel(link)}`"
                :title="t('share-link.revoke')"
                @click="revokeLink(link)"
              />
            </li>
          </ul>
        </section>
        <div v-else-if="isLoading || creating" class="r-share-link__loading">
          <RSpinner />
        </div>
        <REmptyState
          v-else
          variant="boxed"
          size="small"
          icon="mdi-link-variant-off"
          :hint="t('share-link.empty')"
        />
      </div>
    </template>
  </RDialog>
</template>

<style scoped>
.r-share-link__head {
  display: flex;
  flex-direction: column;
  gap: var(--r-space-1);
  min-width: 0;
}
.r-share-link__title {
  font-size: var(--r-font-size-md);
  font-weight: var(--r-font-weight-bold);
  color: var(--r-color-fg);
}
.r-share-link__subtitle {
  font-size: var(--r-font-size-sm);
  color: var(--r-color-fg-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.r-share-link {
  display: flex;
  flex-direction: column;
  gap: var(--r-space-4);
}
.r-share-link__box {
  display: flex;
  align-items: center;
  gap: var(--r-space-2);
  padding: var(--r-space-3);
  background: var(--r-color-bg-elevated);
  border: 1px solid var(--r-color-border);
  border-radius: var(--r-radius-md);
}
.r-share-link__box code {
  flex: 1;
  min-width: 0;
  color: var(--r-color-brand-primary);
  font-family: var(--r-font-family-mono, monospace);
  font-size: var(--r-font-size-sm);
  word-break: break-all;
  user-select: all;
  cursor: text;
}
.r-share-link__hint {
  margin: calc(var(--r-space-2) - var(--r-space-4)) 0 0;
  font-size: var(--r-font-size-sm);
  color: var(--r-color-fg-secondary);
}
/* It stays, so that screen readers announce the hint, but takes no room. */
.r-share-link__hint:empty {
  margin: 0 0 calc(-1 * var(--r-space-4));
}

.r-share-link__new {
  display: flex;
  align-items: flex-end;
  gap: var(--r-space-3);
}
.r-share-link__new > :first-child {
  flex: 1;
  min-width: 0;
}

.r-share-link__label {
  margin: 0 0 var(--r-space-2);
  font-size: var(--r-font-size-sm);
  font-weight: var(--r-font-weight-semibold);
  color: var(--r-color-fg-muted);
}
.r-share-link__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--r-space-2);
  max-height: 280px;
  overflow-y: auto;
}
.r-share-link__row {
  display: flex;
  align-items: center;
  gap: var(--r-space-2);
  padding: var(--r-space-2) var(--r-space-3);
  background: var(--r-color-surface);
  border: 1px solid var(--r-color-border);
  border-radius: var(--r-radius-md);
}
.r-share-link__meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--r-space-1);
  font-size: var(--r-font-size-sm);
  color: var(--r-color-fg);
}
.r-share-link__detail {
  color: var(--r-color-fg-muted);
}
.r-share-link__loading {
  display: grid;
  place-items: center;
  padding: var(--r-space-6);
}

html[data-bp~="xs"] .r-share-link__new {
  flex-direction: column;
  align-items: stretch;
}
html[data-bp~="sm-and-down"] .r-share-link__action {
  width: var(--r-touch-target);
  height: var(--r-touch-target);
}
</style>
