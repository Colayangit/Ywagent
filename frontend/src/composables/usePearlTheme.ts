import { ref } from 'vue'
const THEME_KEY = 'ywagent.theme'
export const isLight = ref(document.body.classList.contains('ui-light'))

export function toggleTheme(): void {
  isLight.value = !isLight.value
  document.body.classList.toggle('ui-light', isLight.value)
  localStorage.setItem(THEME_KEY, isLight.value ? 'light' : 'dark')
}

