<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { errorText, request, requireLogin, session } from '../../api'
import { dateTime, label, money } from '../../display'
import type { OrderSummary } from '../../types'

const kind = ref('')
const orders = ref<OrderSummary[]>([])
const cursor = ref('')
const error = ref('')
const busy = ref(false)
async function load(append = false) {
  if (!session.value) { orders.value = []; return }
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const suffix = '?kind=' + kind.value + (append ? '&before_id=' + encodeURIComponent(cursor.value) : '')
    const result = await request<{ results: OrderSummary[]; next_cursor: string }>('/orders/' + suffix)
    orders.value = append ? [...orders.value, ...result.results] : result.results
    cursor.value = result.next_cursor
  } catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function filter(value: string) { if (!busy.value) { kind.value = value; void load() } }
function open(number: string) { uni.navigateTo({ url: '/pages/order/index?number=' + number }) }
onShow(() => { void load() })
</script>

<template>
  <view class="page">
    <text class="title">我的订单</text>
    <view v-if="!session" class="card"><button class="action" @tap="requireLogin()">登录查看订单</button></view>
    <template v-else>
      <view class="row">
        <button :class="['action', { secondary: kind !== '' }]" @tap="filter('')">全部</button>
        <button :class="['action', { secondary: kind !== 'care' }]" @tap="filter('care')">喂养</button>
        <button :class="['action', { secondary: kind !== 'shop' }]" @tap="filter('shop')">商品</button>
      </view>
      <text v-if="error" class="error">{{ error }}</text>
      <view v-if="!orders.length && !busy" class="card muted">这个分类还没有订单。</view>
      <view v-for="order in orders" :key="order.number" class="card" @tap="open(order.number)">
        <view class="row"><text class="label">{{ order.title }}</text><text class="tag">{{ label(order.status) }}</text></view>
        <view class="row rule"><text class="muted">{{ dateTime(order.created) }}</text><text class="money">{{ money(order.total) }}</text></view>
      </view>
      <button v-if="cursor" class="action secondary" :disabled="busy" @tap="load(true)">加载更多</button>
    </template>
  </view>
</template>
