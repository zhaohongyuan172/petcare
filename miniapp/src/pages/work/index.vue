<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { errorText, request } from '../../api'
import { dateTime, label, percentage } from '../../display'
import type { Metrics, Task } from '../../types'

const tasks = ref<Task[]>([])
const metrics = ref<Metrics>()
const period = ref(30)
const keyword = ref('')
const day = ref('')
const statusIndex = ref(0)
const filters = ['', 'offered', 'accepted', 'started', 'issue', 'done']
const filterNames = ['全部状态', '待接单', '已接单', '服务中', '异常待处理', '已完成']
const error = ref('')
function metricsQuery() {
  const start = new Date()
  start.setDate(start.getDate() - period.value + 1)
  const date = [start.getFullYear(), start.getMonth() + 1, start.getDate()]
    .map(value => String(value).padStart(2, '0')).join('-')
  return '?from=' + date
}
async function changePeriod(days: number) {
  period.value = days
  metrics.value = undefined
  try { metrics.value = await request<Metrics>('/sitter/metrics/' + metricsQuery()) }
  catch (err) { error.value = errorText(err) }
}
async function load() {
  error.value = ''
  try {
    const query = '?q=' + encodeURIComponent(keyword.value) + '&date=' + day.value + '&status=' + filters[statusIndex.value]
    const [list, summary] = await Promise.all([
      request<Task[]>('/sitter/tasks/' + query), request<Metrics>('/sitter/metrics/' + metricsQuery()),
    ])
    tasks.value = list; metrics.value = summary
  } catch (err) { error.value = errorText(err) }
}
function open(id: number) { uni.navigateTo({ url: '/pages/task/index?id=' + id }) }
onShow(load)
</script>

<template>
  <view class="page">
    <view class="hero"><text class="title">喂养师工作台</text><text class="muted">接单、签到并提交服务记录。</text></view>
    <view v-if="metrics" class="card">
      <text class="label">近 {{ period }} 天</text>
      <view class="row rule"><text>接单 {{ metrics.accepted }}</text><text>完成 {{ metrics.completed }} 次</text></view>
      <view class="row"><text>准时率 {{ percentage(metrics.punctual_rate) }}</text><text>异常率 {{ percentage(metrics.issue_rate) }}</text></view>
    </view>
    <view class="row">
      <button :class="['action', { secondary: period !== 7 }]" @tap="changePeriod(7)">近 7 天</button>
      <button :class="['action', { secondary: period !== 30 }]" @tap="changePeriod(30)">近 30 天</button>
    </view>
    <input v-model="keyword" class="field" placeholder="按订单号搜索任务" confirm-type="search" @confirm="load" />
    <view class="row">
      <picker mode="date" :value="day" @change="day = String($event.detail.value)">
        <view class="field">{{ day || '选择日期' }}</view>
      </picker>
      <picker :range="filterNames" :value="statusIndex" @change="statusIndex = Number($event.detail.value)">
        <view class="field">{{ filterNames[statusIndex] }}</view>
      </picker>
    </view>
    <view class="row"><button class="action" @tap="load">筛选</button><button class="action secondary" @tap="day = ''; keyword = ''; statusIndex = 0; load()">重置</button></view>
    <text v-if="error" class="error">{{ error }}</text>
    <view v-else-if="!tasks.length" class="card muted">暂无符合条件的上门任务。</view>
    <view v-for="task in tasks" :key="task.id" class="card" @tap="open(task.id)">
      <view class="row"><text class="label">{{ task.title }}</text><text class="tag">{{ label(task.status) }}</text></view>
      <text class="muted">{{ dateTime(task.starts) }} · {{ task.address.area }}</text>
    </view>
  </view>
</template>
