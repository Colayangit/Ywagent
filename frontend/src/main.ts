import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import './styles/theme.css'
import './styles/theme-light.css'
import './styles/pearl.css'
import './styles/workspace.css'

/* 主题切换（深/浅）：持久化于 localStorage('ywagent.theme')，默认深色。
 * 浅色以 body.ui-light 作用域覆盖同一套 token，无需重载页面。
 * URL 预览钩子：?theme=light|dark 覆盖本次（截图/分享用），?token= 注入登录态。 */
{
  const qp = new URLSearchParams(window.location.search)
  const themeParam = qp.get('theme')
  if (themeParam === 'light' || themeParam === 'dark') {
    localStorage.setItem('ywagent.theme', themeParam)
    qp.delete('theme')
    const qs = qp.toString()
    window.history.replaceState(null, '', `${window.location.pathname}${qs ? '?' + qs : ''}`)
  }
}
if (localStorage.getItem('ywagent.theme') === 'light') {
  document.body.classList.add('ui-light')
}

const app = createApp(App).use(createPinia()).use(router)
app.mount('#app')
