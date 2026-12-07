<script setup lang="ts">
import { reactive, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { demoMode, errorText, request, session, setSession } from '../../api'
import type { Address, Pet, Session } from '../../types'

const pets = ref<Pet[]>([])
const addresses = ref<Address[]>([])
const emptyPet = { name: '', species: '', notes: '' }
const emptyAddress = { contact: '', phone: '', area: '', detail: '' }
const pet = reactive({ ...emptyPet })
const address = reactive({ ...emptyAddress })
const petId = ref<number | null>(null)
const addressId = ref<number | null>(null)
const error = ref('')
const busy = ref(false)

async function load() {
  if (!session.value) { pets.value = []; addresses.value = []; return }
  try {
    const [petRecords, addressRecords] = await Promise.all([request<Pet[]>('/pets/'), request<Address[]>('/addresses/')])
    pets.value = petRecords
    addresses.value = addressRecords
  } catch (err) { error.value = errorText(err) }
}
async function act(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await action(); await load() }
  catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function login(role?: string) {
  return act(async () => {
    if (role) {
      setSession(await request<Session>('/auth/login/', 'POST', { demo_role: role }))
      return
    }
    // #ifdef MP-WEIXIN
    const code = await new Promise<string>((resolve, reject) => uni.login({
      provider: 'weixin', success: (res) => res.code ? resolve(res.code) : reject(new Error('微信授权失败')),
      fail: () => reject(new Error('微信授权失败')),
    }))
    setSession(await request<Session>('/auth/login/', 'POST', { code }))
    // #endif
    // #ifndef MP-WEIXIN
    throw new Error('微信登录请在小程序内进行。')
    // #endif
  })
}
function editPet(value: Pet) {
  petId.value = value.id
  Object.assign(pet, { name: value.name, species: value.species, notes: value.notes })
}
function editAddress(value: Address) {
  addressId.value = value.id
  Object.assign(address, { contact: value.contact, phone: value.phone, area: value.area, detail: value.detail })
}
function savePet() {
  return act(async () => {
    await request(petId.value ? '/pets/' + petId.value + '/' : '/pets/', petId.value ? 'PUT' : 'POST', pet)
    Object.assign(pet, emptyPet); petId.value = null
  })
}
function saveAddress() {
  return act(async () => {
    await request(addressId.value ? '/addresses/' + addressId.value + '/' : '/addresses/', addressId.value ? 'PUT' : 'POST', address)
    Object.assign(address, emptyAddress); addressId.value = null
  })
}
function remove(kind: 'pets' | 'addresses', id: number) {
  uni.showModal({ title: '确认删除这条记录？', success: (result) => {
    if (result.confirm) void act(async () => {
      await request('/' + kind + '/' + id + '/', 'DELETE')
      if (kind === 'pets' && petId.value === id) { Object.assign(pet, emptyPet); petId.value = null }
      if (kind === 'addresses' && addressId.value === id) { Object.assign(address, emptyAddress); addressId.value = null }
    })
  } })
}
function logout() {
  return act(async () => { await request('/auth/logout/', 'POST'); setSession(null) })
}
function workbench() { uni.navigateTo({ url: '/pages/work/index' }) }
onShow(load)
</script>

<template>
  <view class="page">
    <text class="title">我的</text>
    <text v-if="error" class="error">{{ error }}</text>
    <view v-if="!session" class="card">
      <text class="label">登录后管理宠物和订单</text>
      <button v-if="!demoMode" class="action" :disabled="busy" @tap="login()">微信登录</button>
      <template v-else>
        <button class="action" :disabled="busy" @tap="login('user')">用演示宠主登录</button>
        <button class="action secondary" :disabled="busy" @tap="login('sitter')">用演示喂养师登录</button>
      </template>
    </view>
    <template v-else>
      <view class="card">
        <view class="row"><text class="label">{{ session.name }}</text><text v-if="session.sitter" class="tag">喂养师</text></view>
        <button v-if="session.sitter" class="action" @tap="workbench">打开工作台</button>
        <button class="action secondary" :disabled="busy" @tap="logout">退出登录</button>
      </view>
      <text class="heading">宠物档案</text>
      <view v-for="item in pets" :key="item.id" class="card">
        <text class="label">{{ item.name }} · {{ item.species }}</text><text class="muted">{{ item.notes }}</text>
        <view class="row"><button class="action secondary" @tap="editPet(item)">编辑</button><button class="action secondary" @tap="remove('pets', item.id)">删除</button></view>
      </view>
      <view class="card">
        <text class="label">{{ petId ? '编辑宠物' : '添加宠物' }}</text>
        <input v-model="pet.name" class="field" maxlength="40" placeholder="宠物名" />
        <input v-model="pet.species" class="field" maxlength="30" placeholder="种类，例如猫" />
        <textarea v-model="pet.notes" class="field" maxlength="500" placeholder="喂养注意事项（选填）" />
        <button class="action" :disabled="busy" @tap="savePet">保存宠物</button>
      </view>
      <text class="heading">地址簿</text>
      <view v-for="item in addresses" :key="item.id" class="card">
        <text class="label">{{ item.contact }} · {{ item.phone }}</text><text class="muted">{{ item.area }} {{ item.detail }}</text>
        <view class="row"><button class="action secondary" @tap="editAddress(item)">编辑</button><button class="action secondary" @tap="remove('addresses', item.id)">删除</button></view>
      </view>
      <view class="card">
        <text class="label">{{ addressId ? '编辑地址' : '添加地址' }}</text>
        <input v-model="address.contact" class="field" maxlength="40" placeholder="联系人" />
        <input v-model="address.phone" class="field" maxlength="24" type="number" placeholder="联系电话" />
        <input v-model="address.area" class="field" maxlength="60" placeholder="服务区域，例如示范区" />
        <input v-model="address.detail" class="field" maxlength="180" placeholder="详细地址" />
        <button class="action" :disabled="busy" @tap="saveAddress">保存地址</button>
      </view>
    </template>
  </view>
</template>
