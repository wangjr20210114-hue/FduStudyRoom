<script setup lang="ts">
import { onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { useAuthSession } from '@/modules/auth/model/auth-session'
import { AppAlert, AppButton, AppLoading, AppPanel } from '@/shared/components'
import { cancelled, experienceStatus, initializeExperience, resourceMessage, type ExperienceStatus } from '../api'
import '../resource.css'

const { t } = useI18n({ useScope: 'global' })
const label = (key: string, values: Record<string, number | string> = {}) => t('modules.resource.experience.' + key, values)
const { user } = useAuthSession()
const status = ref<ExperienceStatus>()
const error = shallowRef<unknown>()
const busy = ref(false)
const controller = new AbortController()

async function update(initialize = false) {
  if (busy.value) return
  busy.value = true
  error.value = undefined
  try {
    status.value = await (initialize ? initializeExperience(controller.signal) : experienceStatus(controller.signal))
  } catch (cause) {
    if (!cancelled(cause)) error.value = cause
  } finally {
    busy.value = false
  }
}
onMounted(() => update())
onUnmounted(() => controller.abort())
</script>

<template>
  <section class="resource-page">
    <h1 tabindex="-1">{{ label('title') }}</h1>
    <AppPanel :title="label('room')">
      <AppLoading v-if="busy" :label="label('loading')" />
      <AppAlert v-if="error" type="error" :title="label('failed')" :description="resourceMessage(error)">
        <template #actions><AppButton @click="update()">{{ label('refresh') }}</AppButton></template>
      </AppAlert>
      <template v-if="status">
        <template v-if="!status.initialized">
          <p>{{ label('intro') }}</p>
          <AppButton id="initialize-experience" variant="primary" :disabled="busy" @click="update(true)">{{ label('initialize') }}</AppButton>
        </template>
        <template v-else>
          <p id="experience-summary" role="status">{{ label('ready', { name: status.roomName, count: status.enabledSeats }) }}</p>
          <p v-if="!status.bookingEnabled || !status.enabledSeats">{{ label('unavailable') }}</p>
          <div class="resource-actions">
            <RouterLink v-if="status.bookingEnabled && status.enabledSeats && user?.permissions.includes('reservation:read')"
              id="experience-book" :to="{ name: 'rooms', query: { roomId: status.roomId } }">{{ label('book') }}</RouterLink>
            <RouterLink v-if="user?.permissions.includes('reservation:read')" id="experience-history" :to="{ name: 'reservations' }">{{ label('history') }}</RouterLink>
            <RouterLink v-if="user?.permissions.includes('repair:report')" id="experience-repair"
              :to="{ name: 'repairs', query: { roomId: status.roomId } }">{{ label('repair') }}</RouterLink>
          </div>
        </template>
      </template>
    </AppPanel>
  </section>
</template>
