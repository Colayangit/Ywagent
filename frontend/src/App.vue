<script setup lang="ts">
import { computed, provide, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'

import ActionConfirm from '@/components/ui/ActionConfirm.vue'
import { actionConfirmKey } from '@/composables/useActionConfirm'

const dialog = ref<InstanceType<typeof ActionConfirm> | null>(null)
provide(actionConfirmKey, (...args) => dialog.value?.ask(...args) ?? Promise.resolve(false))

const route = useRoute()
const isPublic = computed(() => Boolean(route.meta.public))
</script>

<template>
  <router-view v-if="isPublic" />
  <AppShell v-else />
  <ActionConfirm :key="route.fullPath" ref="dialog" />
</template>
