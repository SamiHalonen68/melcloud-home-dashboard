<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { auth, api, bus, logout } from './api.js'

const router = useRouter()
const unread = ref(0)
let timer = null

async function refreshBadge() {
  if (!auth.token) return
  try {
    const s = await api('/status')
    unread.value = s.unacknowledged_alerts
  } catch { /* not critical */ }
}

function doLogout() {
  logout()
  router.push('/login')
}

onMounted(() => {
  refreshBadge()
  timer = setInterval(refreshBadge, 30000)
})
onUnmounted(() => clearInterval(timer))
watch(() => router.currentRoute.value.path, refreshBadge)
watch(() => bus.alertsChanged, refreshBadge)
</script>

<template>
  <nav v-if="auth.token" class="nav">
    <div class="inner">
      <span class="brand">🔥 Lampo</span>
      <RouterLink to="/">Tila</RouterLink>
      <RouterLink to="/history">Historia</RouterLink>
      <RouterLink to="/energy">Sähkö</RouterLink>
      <RouterLink to="/alerts">
        Hälytykset
        <span v-if="unread" class="badge">{{ unread > 99 ? '99+' : unread }}</span>
      </RouterLink>
      <RouterLink to="/rules">Säännöt</RouterLink>
      <a href="#" class="logout" @click.prevent="doLogout">Kirjaudu ulos</a>
    </div>
  </nav>
  <main class="container">
    <RouterView />
  </main>
</template>
