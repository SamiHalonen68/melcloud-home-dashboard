import { createRouter, createWebHistory } from 'vue-router'
import { auth } from './api.js'
import LoginView from './views/LoginView.vue'
import DashboardView from './views/DashboardView.vue'
import HistoryView from './views/HistoryView.vue'
import AlertsView from './views/AlertsView.vue'
import EnergyView from './views/EnergyView.vue'
import RulesView from './views/RulesView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/', component: DashboardView },
    { path: '/history', component: HistoryView },
    { path: '/energy', component: EnergyView },
    { path: '/alerts', component: AlertsView },
    { path: '/rules', component: RulesView },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (!to.meta.public && !auth.token) return '/login'
  if (to.path === '/login' && auth.token) return '/'
})

export default router
