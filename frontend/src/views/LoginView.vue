<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { login } from '../api.js'

const router = useRouter()
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await login(password.value)
    router.push('/')
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="card" style="max-width: 360px; margin: 15vh auto 0">
    <h1>🔥 Lampo</h1>
    <p class="muted small">VILP-ohjaus</p>
    <form @submit.prevent="submit">
      <div class="field">
        <label for="pw">Salasana</label>
        <input id="pw" v-model="password" type="password" autocomplete="current-password" autofocus />
      </div>
      <p v-if="error" style="color: var(--critical)">{{ error }}</p>
      <button class="primary" style="width: 100%" :disabled="busy || !password">Kirjaudu</button>
    </form>
  </div>
</template>
