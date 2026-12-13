import { inject, type InjectionKey } from 'vue'
import type ActionConfirm from '@/components/ui/ActionConfirm.vue'

type Ask = InstanceType<typeof ActionConfirm>['ask']
export const actionConfirmKey: InjectionKey<Ask> = Symbol('actionConfirm')

export function useActionConfirm(): Ask {
  const ask = inject(actionConfirmKey)
  if (!ask) throw new Error('ActionConfirm provider is missing')
  return ask
}
