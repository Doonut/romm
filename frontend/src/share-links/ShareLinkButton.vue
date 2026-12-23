<script setup lang="ts">
// ShareLinkButton: creates a public link to a game, from the action row of its page.
import { useI18n } from "vue-i18n";
import { RIcon, RTooltip } from "@/lib";
import { useShareLinks } from "@/share-links/useShareLinks";
import type { SimpleRom } from "@/stores/roms";

defineOptions({ inheritAttrs: false });

const props = defineProps<{ rom: SimpleRom; size: "default" | "large" }>();

const { t } = useI18n();
const { canShare, share } = useShareLinks(() => props.rom);
</script>

<template>
  <!-- `r-game-btn` is how the row's gamepad navigation finds its buttons. -->
  <button
    v-if="canShare"
    type="button"
    class="r-game-btn r-share-link-btn"
    :class="`r-share-link-btn--${size}`"
    :aria-label="t('share-link.share')"
    @click="share"
  >
    <RIcon icon="mdi-link-variant" />
    <RTooltip activator="parent" :text="t('share-link.share')" location="top" />
  </button>
</template>

<style scoped>
/* Looks like the `surface` variant of GameActionButton, whose own styles are scoped to it. */
.r-share-link-btn {
  appearance: none;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid var(--r-color-border-strong);
  border-radius: var(--r-radius-pill);
  background: var(--r-color-surface);
  color: var(--r-color-fg-secondary);
  backdrop-filter: blur(20px);
  cursor: pointer;
  transition:
    background var(--r-motion-fast) var(--r-motion-ease-out),
    color var(--r-motion-fast) var(--r-motion-ease-out),
    transform var(--r-motion-fast) var(--r-motion-ease-out);
}
.r-share-link-btn:hover {
  background: var(--r-color-surface-hover);
  color: var(--r-color-fg);
}
.r-share-link-btn:active {
  transform: scale(0.94);
}
.r-share-link-btn--default {
  width: 40px;
  height: 40px;
}
.r-share-link-btn--default :deep(.mdi) {
  font-size: 20px;
}
.r-share-link-btn--large {
  width: 44px;
  height: 44px;
}
.r-share-link-btn--large :deep(.mdi) {
  font-size: 22px;
}
</style>
