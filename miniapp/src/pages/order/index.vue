<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { errorText, request, requireLogin } from '../../api'
import { dateTime, label, money } from '../../display'
import type { Order, Payment, Ticket, Visit } from '../../types'

const number = ref('')
const order = ref<Order>()
const tickets = ref<Ticket[]>([])
const busy = ref(false)
const error = ref('')
const message = ref('')
const refundTarget = ref<number | null>(null)
const reason = ref('')
const rating = ref(5)
const comment = ref('')
const subject = ref('')
const description = ref('')
const path = () => '/orders/' + number.value + '/'
async function load() {
  if (!number.value || !requireLogin()) return
  const [details, reports] = await Promise.all([request<Order>(path()), request<Ticket[]>(path() + 'tickets/')])
  order.value = details
  tickets.value = reports
}
async function act(action: () => Promise<void>) {
  if (busy.value) return
  error.value = ''
  message.value = ''
  busy.value = true
  try { await action(); await load() }
  catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function confirmCancel() {
  uni.showModal({ title: '取消这笔待付款订单？', success: (result) => {
    if (result.confirm) void operate('cancel')
  } })
}
function operate(action: string) { return act(async () => { await request(path() + action + '/', 'POST') }) }
function pay() {
  return act(async () => {
    const result = await request<Payment>(path() + 'pay/', 'POST')
    if (result.mode === 'wechat') {
      // #ifdef MP-WEIXIN
      if (!result.parameters) throw new Error('缺少支付参数')
      const parameters = result.parameters
      try {
        await new Promise<void>((resolve, reject) => uni.requestPayment({
          provider: 'wxpay', ...parameters, success: () => resolve(), fail: reject,
        }))
      } catch {
        message.value = '收银台已退出，订单状态以微信查单为准。'
      }
      await request(path() + 'sync/', 'POST')
      // #endif
      // #ifndef MP-WEIXIN
      throw new Error('请从微信小程序打开此订单完成支付。')
      // #endif
    }
  })
}
function canRefund(visit: Visit) {
  return order.value?.status === 'paid' && !visit.refund_pending && ['waiting','offered','accepted','issue'].includes(visit.status)
}
function applyRefund() {
  return act(async () => {
    const data = refundTarget.value ? { visit: refundTarget.value, reason: reason.value } : { reason: reason.value }
    await request(path() + 'refunds/', 'POST', data)
    reason.value = ''; refundTarget.value = null
  })
}
function submitReview() {
  return act(async () => { await request(path() + 'review/', 'POST', { rating: rating.value, comment: comment.value }) })
}
function submitTicket() {
  return act(async () => {
    await request(path() + 'tickets/', 'POST', { subject: subject.value, description: description.value })
    subject.value = ''; description.value = ''
  })
}
function photo(url: string) { uni.previewImage({ urls: [url] }) }
onLoad((options) => { number.value = options?.number || '' })
onShow(async () => { try { await load() } catch (err) { error.value = errorText(err) } })
</script>

<template>
  <view class="page">
    <text v-if="error" class="error">{{ error }}</text>
    <text v-if="message" class="muted">{{ message }}</text>
    <template v-if="order">
      <view class="hero stack">
        <text class="title">{{ order.title }}</text>
        <view class="row"><text>{{ label(order.status) }}</text><text>{{ money(order.total) }}</text></view>
        <text class="muted">订单号 {{ order.number }}</text>
      </view>
      <view class="card stack">
        <text>{{ order.address.contact }} · {{ order.address.phone }}</text>
        <text class="muted">{{ order.address.area }} {{ order.address.detail }}</text>
        <text v-if="order.pet.name" class="muted">宠物 · {{ order.pet.name }}</text>
        <text v-if="order.quantity" class="muted">购买数量 · {{ order.quantity }}</text>
        <text v-if="order.tracking" class="label">{{ order.carrier }} · {{ order.tracking }}</text>
        <template v-if="order.status === 'pending'">
          <text class="muted">最晚付款 {{ dateTime(order.expires) }}</text>
          <button class="action" :disabled="busy" @tap="pay">支付订单</button>
          <button class="action secondary" :disabled="busy" @tap="operate('sync')">查询付款结果</button>
          <button class="action secondary" :disabled="busy" @tap="confirmCancel">取消待付款订单</button>
        </template>
        <button v-if="order.kind === 'shop' && order.status === 'shipped'" class="action" :disabled="busy" @tap="operate('receive')">确认收货</button>
      </view>
      <template v-if="order.visits.length">
        <text class="heading">上门服务记录</text>
        <view v-for="visit in order.visits" :key="visit.id" class="card">
          <view class="row"><text class="label">{{ dateTime(visit.starts) }}</text><text class="tag">{{ label(visit.status) }}</text></view>
          <view v-for="entry in visit.logs" :key="entry.id" class="rule">
            <view class="row"><text>{{ label(entry.event) }}</text><text class="muted">{{ dateTime(entry.created) }}</text></view>
            <text v-if="entry.note" class="muted">{{ entry.note }}</text>
            <text v-if="entry.checklist.length" class="muted">{{ entry.checklist.join('、') }}</text>
            <image v-if="entry.photo" class="photo" :src="entry.photo" mode="aspectFill" @tap="photo(entry.photo)" />
          </view>
          <button v-if="canRefund(visit)" class="action secondary" @tap="refundTarget = visit.id">申请取消本次服务</button>
        </view>
      </template>
      <button v-if="order.kind === 'shop' && ['paid','shipped','complete'].includes(order.status) && !order.refunds.some(item => ['requested','submitted','success'].includes(item.status))" class="action secondary" @tap="refundTarget = 0">申请商品退款</button>
      <view v-if="refundTarget !== null" class="card">
        <text class="label">申请退款{{ refundTarget ? ' · 上门任务 #' + refundTarget : '' }}</text>
        <textarea v-model="reason" class="field" maxlength="240" placeholder="请填写原因" />
        <button class="action" :disabled="busy || !reason.trim()" @tap="applyRefund">提交申请</button>
        <button class="action secondary" @tap="refundTarget = null">返回</button>
      </view>
      <view v-for="item in order.refunds" :key="item.number" class="card">
        <view class="row"><text class="label">退款 {{ money(item.amount) }}</text><text class="tag">{{ label(item.status) }}</text></view>
        <text class="muted">{{ item.decision_note || item.reason }}</text>
      </view>
      <view v-if="order.kind === 'care' && order.status === 'complete'" class="card">
        <text class="label">服务评价</text>
        <text v-if="order.review">{{ order.review.rating }} 星 · {{ order.review.comment }}</text>
        <template v-else>
          <picker :range="['1 星', '2 星', '3 星', '4 星', '5 星']" :value="rating - 1" @change="rating = Number($event.detail.value) + 1">
            <view class="field">{{ rating }} 星　›</view>
          </picker>
          <textarea v-model="comment" class="field" maxlength="500" placeholder="评价内容（选填）" />
          <button class="action" :disabled="busy" @tap="submitReview">提交评价</button>
        </template>
      </view>
      <text class="heading">订单客服</text>
      <view v-for="ticket in tickets" :key="ticket.id" class="card stack">
        <view class="row"><text class="label">{{ ticket.subject }}</text><text class="tag">{{ ticket.status === 'done' ? '已处理' : label(ticket.status) }}</text></view>
        <text class="muted">{{ ticket.description }}</text><text v-if="ticket.resolution">处理结果 · {{ ticket.resolution }}</text>
      </view>
      <view class="card">
        <input v-model="subject" class="field" maxlength="100" placeholder="问题标题" />
        <textarea v-model="description" class="field" maxlength="1000" placeholder="说明需要客服协助的问题" />
        <button class="action" :disabled="busy || !subject.trim() || !description.trim()" @tap="submitTicket">联系客服</button>
      </view>
      <button class="action secondary" :disabled="busy" @tap="act(async () => {})">刷新订单</button>
    </template>
  </view>
</template>
