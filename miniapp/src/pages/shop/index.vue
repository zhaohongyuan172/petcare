<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { errorText, request } from '../../api'
import { money } from '../../display'
import type { Product } from '../../types'

const query = ref('')
const products = ref<Product[]>([])
const error = ref('')
async function load() {
  error.value = ''
  try { products.value = await request<Product[]>('/products/?q=' + encodeURIComponent(query.value)) }
  catch (err) { error.value = errorText(err) }
}
function open(id: number) {
  uni.navigateTo({ url: '/pages/checkout/index?kind=shop&id=' + id })
}
onShow(load)
</script>

<template>
  <view class="page">
    <text class="title">宠物商城</text>
    <input v-model="query" class="field" placeholder="搜索商品和分类" confirm-type="search" @confirm="load" />
    <button class="action secondary" @tap="load">搜索</button>
    <text v-if="error" class="error">{{ error }}</text>
    <view v-else-if="!products.length" class="card muted">暂时没有匹配的商品。</view>
    <view v-for="product in products" :key="product.id" class="card">
      <image v-if="product.image_url" class="product-image" :src="product.image_url" mode="aspectFill" />
      <view class="row"><text class="label">{{ product.name }}</text><text v-if="product.category" class="tag">{{ product.category }}</text></view>
      <text class="muted">{{ product.description }}</text>
      <view class="row rule"><text class="money">{{ product.skus.length ? money(Math.min(...product.skus.map(sku => sku.price))) + ' 起' : '暂不可购' }}</text></view>
      <button class="action" @tap="open(product.id)">查看规格</button>
    </view>
  </view>
</template>
