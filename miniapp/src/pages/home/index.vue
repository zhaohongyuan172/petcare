<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { errorText, request } from '../../api'
import { money } from '../../display'
import type { Banner, Service } from '../../types'

const query = ref('')
const services = ref<Service[]>([])
const banners = ref<Banner[]>([])
const error = ref('')
const slides = computed(() => banners.value.filter(item => item.placement === 'carousel'))
const ads = computed(() => banners.value.filter(item => item.placement === 'ad'))
async function load() {
  error.value = ''
  try {
    const [catalog, placements] = await Promise.all([
      request<Service[]>('/services/?q=' + encodeURIComponent(query.value)),
      request<Banner[]>('/banners/'),
    ])
    services.value = catalog
    banners.value = placements
  } catch (err) { error.value = errorText(err) }
}
function open(kind: string, id: number) {
  uni.navigateTo({ url: '/pages/checkout/index?kind=' + kind + '&id=' + id })
}
function banner(item: Banner) {
  if (item.service) open('care', item.service)
  else if (item.product) open('shop', item.product)
}
onShow(load)
</script>

<template>
  <view class="page">
    <view class="hero">
      <text class="title">上门喂养</text>
      <text class="muted">预约上门照护，随时查看服务记录。</text>
    </view>
    <swiper v-if="slides.length" class="banner-swipe" autoplay circular>
      <swiper-item v-for="item in slides" :key="item.id">
        <image class="banner" :src="item.image_url" :aria-label="item.title" mode="aspectFill" @tap="banner(item)" />
      </swiper-item>
    </swiper>
    <input v-model="query" class="field" placeholder="搜索服务" confirm-type="search" @confirm="load" />
    <button class="action secondary" @tap="load">搜索</button>
    <text class="heading">可预约服务</text>
    <text v-if="error" class="error">{{ error }}</text>
    <text v-else-if="!services.length" class="muted">暂时没有匹配的服务。</text>
    <view v-for="service in services" :key="service.id" class="card">
      <view class="row"><text class="label">{{ service.name }}</text><text class="money">{{ money(service.price) }}/次</text></view>
      <text class="muted">{{ service.description }}</text>
      <button class="action" @tap="open('care', service.id)">查看时段</button>
    </view>
    <view v-for="item in ads" :key="item.id" class="card" @tap="banner(item)">
      <image class="banner" :src="item.image_url" :aria-label="item.title" mode="aspectFill" />
      <text class="label">{{ item.title }}</text>
    </view>
  </view>
</template>
