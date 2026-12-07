<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { errorText, intentKey, request, requireLogin, session } from '../../api'
import { dateTime, money } from '../../display'
import type { Address, Order, Pet, Product, Selection, Service, Slot } from '../../types'

const kind = ref<'care' | 'shop'>('care')
const id = ref(0)
const service = ref<Service>()
const product = ref<Product>()
const pets = ref<Pet[]>([])
const addresses = ref<Address[]>([])
const slots = ref<Slot[]>([])
const petIndex = ref(0)
const addressIndex = ref(0)
const skuIndex = ref(0)
const selected = ref<number[]>([])
const quantity = ref(1)
const error = ref('')
const busy = ref(false)
const retries = new Map<string, { key: string; total: number }>()
const address = computed(() => addresses.value[addressIndex.value])
const sku = computed(() => product.value?.skus[skuIndex.value])
const subtotal = computed(() => kind.value === 'care' ? (service.value?.price || 0) * selected.value.length : (sku.value?.price || 0) * quantity.value)

async function loadSlots() {
  if (kind.value !== 'care') return
  const area = address.value?.area || ''
  slots.value = await request<Slot[]>('/slots/?service=' + id.value + '&area=' + encodeURIComponent(area))
}
async function load() {
  if (!id.value) return
  try {
    if (kind.value === 'care') service.value = await request<Service>('/services/' + id.value + '/')
    else product.value = await request<Product>('/products/' + id.value + '/')
    if (session.value) {
      addresses.value = await request<Address[]>('/addresses/')
      if (kind.value === 'care') pets.value = await request<Pet[]>('/pets/')
    }
    await loadSlots()
  } catch (err) { error.value = errorText(err) }
}
onLoad((options) => { id.value = Number(options?.id); kind.value = options?.kind === 'shop' ? 'shop' : 'care' })
onShow(load)
async function changeAddress(index: number) {
  addressIndex.value = index
  selected.value = []
  try { await loadSlots() } catch (err) { error.value = errorText(err) }
}
function changeQuantity(step: number) {
  quantity.value = Math.max(1, Math.min(sku.value?.stock || 1, 20, quantity.value + step))
}
function openProfile() { uni.switchTab({ url: '/pages/profile/index' }) }
async function submit() {
  if (busy.value || !requireLogin()) return
  error.value = ''
  const pet = pets.value[petIndex.value]
  if (!address.value || (kind.value === 'care' && (!pet || !selected.value.length)) || (kind.value === 'shop' && !sku.value)) {
    error.value = '请选择完整的订单信息。'
    return
  }
  const payload: Selection = kind.value === 'care'
    ? { kind: 'care', address: address.value.id, pet: pet.id, slots: [...selected.value].sort((a, b) => a - b) }
    : { kind: 'shop', address: address.value.id, sku: sku.value!.id, quantity: quantity.value }
  const fingerprint = JSON.stringify(payload)
  busy.value = true
  try {
    let attempt = retries.get(fingerprint)
    if (!attempt) {
      const quote = await request<{ total: number }>('/quote/', 'POST', payload)
      if (quote.total !== subtotal.value) {
        await load()
        throw new Error('价格已变化，请重新确认后下单。')
      }
      attempt = { key: intentKey(), total: quote.total }
      retries.set(fingerprint, attempt)
    }
    const order = await request<Order>('/orders/', 'POST', { ...payload, expected_total: attempt.total, request_key: attempt.key })
    uni.redirectTo({ url: '/pages/order/index?number=' + order.number })
  } catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
</script>

<template>
  <view class="page">
    <text class="title">{{ service?.name || product?.name || '确认下单' }}</text>
    <view v-if="service || product" class="card">
      <image v-if="product?.image_url" class="product-image" :src="product.image_url" mode="aspectFill" />
      <text>{{ service?.description || product?.description }}</text>
      <view v-if="service" class="rule">
        <text class="money">{{ money(service.price) }}/次</text>
        <text class="muted"> · {{ service.checklist.join('、') }}</text>
      </view>
    </view>
    <view v-if="!session" class="card"><button class="action" @tap="requireLogin()">登录后预约或购买</button></view>
    <template v-else>
      <view class="card stack">
        <text class="label">{{ kind === 'shop' ? '收货地址' : '上门地址' }}</text>
        <picker v-if="addresses.length" :range="addresses" range-key="detail" :value="addressIndex" @change="changeAddress(Number($event.detail.value))">
          <view class="field">{{ address?.area }} {{ address?.detail }}　›</view>
        </picker>
        <button v-else class="action secondary" @tap="openProfile">添加地址</button>
        <template v-if="kind === 'care'">
          <text class="label">宠物</text>
          <picker v-if="pets.length" :range="pets" range-key="name" :value="petIndex" @change="petIndex = Number($event.detail.value)">
            <view class="field">{{ pets[petIndex]?.name }}　›</view>
          </picker>
          <button v-else class="action secondary" @tap="openProfile">添加宠物档案</button>
        </template>
      </view>
      <view v-if="kind === 'care'" class="card">
        <text class="label">上门时段 · 可多选</text>
        <checkbox-group v-if="address" @change="selected = $event.detail.value.map(Number)">
          <label v-for="slot in slots" :key="slot.id" class="choice">
            <checkbox :value="String(slot.id)" :checked="selected.includes(slot.id)" color="#205b42" />
            {{ dateTime(slot.starts) }} · 剩 {{ slot.remaining }} 个名额
          </label>
        </checkbox-group>
        <text v-if="!slots.length || !address" class="muted">当前地址暂无可约时段。</text>
      </view>
      <view v-else-if="product" class="card">
        <text class="label">商品规格</text>
        <picker v-if="product.skus.length" :range="product.skus" range-key="label" :value="skuIndex" @change="skuIndex = Number($event.detail.value); quantity = 1">
          <view class="field">{{ sku?.label }}　›</view>
        </picker>
        <view v-if="sku" class="row"><text class="muted">可售 {{ sku.stock }} 件</text><text class="money">{{ money(sku.price) }}</text></view>
        <view v-if="sku" class="row"><button class="action secondary" @tap="changeQuantity(-1)">−</button><text>{{ quantity }}</text><button class="action secondary" @tap="changeQuantity(1)">+</button></view>
      </view>
      <view class="card row"><text>预计合计</text><text class="money">{{ money(subtotal) }}</text></view>
      <button class="action" :disabled="busy || subtotal <= 0" @tap="submit">提交订单</button>
    </template>
    <text v-if="error" class="error">{{ error }}</text>
  </view>
</template>
