<script setup lang="ts">
/* 组件预览页（开发用，后续可下线）：ui/ 基础组件 story 示例 */
import { ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'

const inputText = ref('')
const inputError = ref('')
const drawerOpen = ref(false)
const retrying = ref(false)

const columns: TableColumn[] = [
  { key: 'no', title: '工单号', width: '180px', mono: true },
  { key: 'system', title: '系统' },
  { key: 'status', title: '状态', width: '120px' },
]
const rows = [
  { no: 'TCK-20261130-000088', system: '内部工单', status: '处理中' },
  { no: 'EMS-77213', system: 'EMS 外部系统', status: '已外发' },
]
const emptyRows: Array<Record<string, unknown>> = []

function showError(): void {
  inputError.value = '示例校验错误：内容不能为空'
}

function onRetry(): void {
  retrying.value = true
  setTimeout(() => (retrying.value = false), 800)
}
</script>

<template>
  <div class="preview">
    <h1 class="preview__title">组件预览 /dev/preview（开发用，后续可下线）</h1>

    <section class="story">
      <h2>BaseButton</h2>
      <div class="row">
        <BaseButton type="primary">主要操作</BaseButton>
        <BaseButton>次要操作</BaseButton>
        <BaseButton type="danger">危险操作</BaseButton>
        <BaseButton type="primary" loading>加载中</BaseButton>
        <BaseButton disabled>禁用</BaseButton>
      </div>
    </section>

    <section class="story">
      <h2>BaseInput</h2>
      <div class="row col">
        <BaseInput v-model="inputText" label="名称" placeholder="请输入名称" style="max-width: 280px" />
        <BaseInput v-model="inputText" label="名称（错误态）" error="必填字段" style="max-width: 280px" />
        <BaseButton @click="showError">触发示例赋值</BaseButton>
      </div>
    </section>

    <section class="story">
      <h2>BaseTable</h2>
      <BaseTable :columns="columns" :rows="rows" row-key="no" />
      <h3>空态插槽</h3>
      <BaseTable :columns="columns" :rows="emptyRows" row-key="no">
        <template #empty>
          <EmptyState text="暂无工单" hint="创建事件后会自动生成工单" />
        </template>
      </BaseTable>
    </section>

    <section class="story">
      <h2>BaseDrawer</h2>
      <BaseButton type="primary" @click="drawerOpen = true">打开右抽屉</BaseButton>
      <BaseDrawer v-model:open="drawerOpen" title="运行详情（示例）" :width="420">
        <p>演示抽屉内容：SSE sequence、tool 耗时等运行细节按设计定稿只出现在运行抽屉。</p>
        <template #footer>
          <BaseButton @click="drawerOpen = false">关闭</BaseButton>
        </template>
      </BaseDrawer>
    </section>

    <section class="story">
      <h2>StatusTag（语义色，一行 ≤2）</h2>
      <div class="row">
        <StatusTag tone="critical" text="HIGH" />
        <StatusTag tone="warning" text="RECOVERING" />
      </div>
      <div class="row">
        <StatusTag tone="ok" text="已恢复" />
        <StatusTag tone="neutral" text="UNKNOWN" />
      </div>
    </section>

    <section class="story">
      <h2>EmptyState / ErrorState</h2>
      <div class="row two">
        <div class="box"><EmptyState text="暂无数据" hint="下拉刷新或调整时间范围" /></div>
        <div class="box">
          <ErrorState
            text="分析结果加载失败"
            detail="CONV-1022：运行缓冲已过期，请重新发起分析"
            request-id="01JD8EXAMPLE"
            :retrying="retrying"
            @retry="onRetry"
          />
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.preview {
  padding: 20px 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
  max-width: 860px;
}
.preview__title {
  font-size: 20px;
  font-weight: 700;
}
.story {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.story h2 {
  font-size: 14px;
  font-weight: 600;
  color: var(--txt);
}
.story h3 {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--txt-2);
}
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.row.col {
  flex-direction: column;
  align-items: flex-start;
}
.row.two {
  align-items: stretch;
}
.box {
  flex: 1;
  border: 1px solid var(--line);
  border-radius: 8px;
  min-width: 260px;
}
</style>
