import { createRouter, createWebHistory } from 'vue-router'
import { getToken } from '@/api/client'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'chat', component: () => import('@/views/ChatView.vue') },
    {
      path: '/incidents',
      name: 'incident-list',
      component: () => import('@/views/IncidentsListView.vue'),
    },
    {
      path: '/incidents/:id',
      name: 'incident-detail',
      component: () => import('@/views/IncidentDetailView.vue'),
    },
    {
      path: '/tickets',
      name: 'tickets',
      component: () => import('@/views/TicketsView.vue'),
    },
    {
      path: '/jobs',
      name: 'jobs',
      component: () => import('@/views/JobsView.vue'),
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    /* ---- 开发预览（后续可下线） ---- */
    {
      path: '/dev/preview',
      name: 'dev-preview',
      component: () => import('@/views/dev/DevPreviewView.vue'),
      meta: { public: true, dev: true },
    },
    {
      path: '/dev/list',
      name: 'dev-list',
      component: () => import('@/views/dev/DevListDemo.vue'),
      meta: { public: true, dev: true },
    },
    {
      path: '/dev/detail',
      name: 'dev-detail',
      component: () => import('@/views/dev/DevDetailDemo.vue'),
      meta: { public: true, dev: true },
    },
    {
      path: '/dev/form',
      name: 'dev-form',
      component: () => import('@/views/dev/DevFormDemo.vue'),
      meta: { public: true, dev: true },
    },
  ],
})

/* 路由守卫：无 token 访问业务页跳 /login（/dev/* 为开发预览，公开） */
router.beforeEach((to) => {
  if (to.meta.public) return true
  if (!getToken()) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  return true
})
