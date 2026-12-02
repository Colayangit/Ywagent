<script setup lang="ts">
/* 复核表单抽屉（M1-FE-02）：
 * 字段 actualRootCause / basis / disposalResult；expectedRevision 随表单隐藏提交；
 * COMMON-1409 冲突时展示 ErrorState「他人已更新，请刷新后重试」+ 重新加载按钮 */
import { ref, watch } from 'vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { ApiClientError } from '@/api/client'
import { useIncidentStore } from '@/stores/incident'

const props = defineProps<{ incidentId: string }>()
const open = defineModel<boolean>('open', { default: false })

const incident = useIncidentStore()

const actualRootCause = ref('')
const basis = ref('')
const disposalResult = ref('')
const submitting = ref(false)
const submitError = ref('')
const conflict = ref(false)
const reloading = ref(false)

watch(open, (v) => {
  if (v) {
    actualRootCause.value = ''
    basis.value = ''
    disposalResult.value = ''
    submitError.value = ''
    conflict.value = false
  }
})

const CONFLICT_CODE = 'COMMON-1409'

async function submit(): Promise<void> {
  if (!actualRootCause.value || !basis.value || !disposalResult.value) {
    submitError.value = '请填写完整根因、依据与处置结果'
    return
  }
  submitting.value = true
  submitError.value = ''
  conflict.value = false
  try {
    // expectedRevision 取当前详情 revision，随表单一并提交（隐藏字段）
    await incident.submitReview(props.incidentId, {
      actualRootCause: actualRootCause.value,
      basis: basis.value,
      disposalResult: disposalResult.value,
      expectedRevision: incident.record?.expectedRevision ?? 0,
    })
    open.value = false
  } catch (e) {
    if (e instanceof ApiClientError && e.code === CONFLICT_CODE) {
      conflict.value = true
    } else {
      submitError.value = e instanceof Error ? e.message : '提交失败'
    }
  } finally {
    submitting.value = false
  }
}

/** 冲突后重新加载详情（刷新 expectedRevision），成功后回到表单 */
async function reloadAfterConflict(): Promise<void> {
  reloading.value = true
  try {
    await incident.load(props.incidentId)
    conflict.value = false
  } finally {
    reloading.value = false
  }
}
</script>

<template>
  <BaseDrawer v-model:open="open" title="人工复核" :width="460">
    <template v-if="conflict">
      <ErrorState
        text="他人已更新，请刷新后重试"
        detail="复核提交遇到修订冲突（COMMON-1409），重新加载后将获取最新修订号"
        :retrying="reloading"
        retry-text="重新加载"
        @retry="reloadAfterConflict"
      />
    </template>
    <template v-else>
      <div class="review-form">
        <label class="rf-field">
          <span class="rf-label">实际根因</span>
          <textarea v-model="actualRootCause" class="rf-textarea" rows="3" placeholder="填写经复核确认的实际根因" />
        </label>
        <label class="rf-field">
          <span class="rf-label">依据</span>
          <textarea v-model="basis" class="rf-textarea" rows="3" placeholder="证据与判定依据（引用规则 / 指标 / 时间线）" />
        </label>
        <label class="rf-field">
          <span class="rf-label">处置结果</span>
          <textarea v-model="disposalResult" class="rf-textarea" rows="3" placeholder="已执行的处置动作与结果" />
        </label>
        <!-- expectedRevision 隐藏提交（乐观锁 CAS，冲突 COMMON-1409） -->
        <input type="hidden" name="expected_revision" :value="incident.record?.expectedRevision ?? 0" />
        <p v-if="submitError" class="rf-error">{{ submitError }}</p>
        <p class="rf-hint">提交将携带当前修订号 expected_revision；他人先行更新时返回修订冲突，需刷新后重试。</p>
      </div>
    </template>
    <template v-if="!conflict" #footer>
      <BaseButton @click="open = false">取消</BaseButton>
      <BaseButton type="primary" :loading="submitting" @click="submit">提交复核</BaseButton>
    </template>
  </BaseDrawer>
</template>

<style scoped>
.review-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.rf-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.rf-label {
  font-size: 12px;
  color: var(--txt-2);
}
.rf-textarea {
  padding: 8px 10px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--panel-2);
  color: var(--txt);
  font-size: 12.5px;
  line-height: 1.6;
  resize: vertical;
  min-height: 64px;
}
.rf-textarea::placeholder {
  color: var(--txt-3);
}
.rf-textarea:hover {
  border-color: var(--line-hi);
}
.rf-textarea:focus {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.rf-error {
  font-size: 12px;
  color: var(--sev);
}
.rf-hint {
  font-size: 12px;
  color: var(--txt-3);
  line-height: 1.6;
}
</style>
