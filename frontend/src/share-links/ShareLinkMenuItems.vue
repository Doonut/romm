<script setup lang="ts">
// ShareLinkMenuItems: the share entries of a game's "more actions" menu.
import { useI18n } from "vue-i18n";
import { RMenuItem } from "@/lib";
import { useShareLinks } from "@/share-links/useShareLinks";
import type { SimpleRom } from "@/stores/roms";

defineOptions({ inheritAttrs: false });

const props = defineProps<{ rom: SimpleRom | null }>();

const emit = defineEmits<{ (e: "close"): void }>();

const { t } = useI18n();
const { canShare, share, manage } = useShareLinks(() => props.rom);

function run(action: () => void) {
  action();
  emit("close");
}
</script>

<template>
  <template v-if="canShare">
    <RMenuItem
      :label="t('share-link.share')"
      icon="mdi-link-variant-plus"
      @click="run(share)"
    />
    <RMenuItem
      :label="t('share-link.manage')"
      icon="mdi-link-variant"
      @click="run(manage)"
    />
  </template>
</template>
