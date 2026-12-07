<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { errorText, request, upload } from '../../api'
import { dateTime, label } from '../../display'
import type { Task } from '../../types'

const id = ref(0)
const task = ref<Task>()
const error = ref('')
const note = ref('')
const selected = ref<string[]>([])
const photo = ref('')
const busy = ref(false)
const path = () => '/sitter/tasks/' + id.value + '/'
async function load() {
  try { task.value = await request<Task>(path()) }
  catch (err) { error.value = errorText(err) }
}
async function act(action: string) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try {
    if (action === 'finish') {
      if (!photo.value) throw new Error('请先选择完工照片')
      await upload(path(), photo.value, { action, note: note.value, checklist: JSON.stringify(selected.value) })
    } else {
      await request(path(), 'POST', { action, note: note.value })
    }
    if (action === 'reject') { uni.navigateBack(); return }
    note.value = ''
    await load()
  } catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function selectImage() {
  uni.chooseImage({
    count: 1, sizeType: ['compressed'],
    success: (result) => { photo.value = typeof result.tempFilePaths === 'string' ? result.tempFilePaths : result.tempFilePaths[0] },
  })
}
function preview(url: string) { uni.previewImage({ urls: [url] }) }
onLoad((options) => { id.value = Number(options?.id) })
onShow(load)
</script>

<template>
  <view class="page">
    <text v-if="error" class="error">{{ error }}</text>
    <template v-if="task">
      <view class="hero">
        <text class="title">{{ task.title }}</text>
        <view class="row"><text>{{ dateTime(task.starts) }}</text><text>{{ label(task.status) }}</text></view>
      </view>
      <view class="card stack">
        <text class="label">{{ task.pet.name }} · {{ task.pet.species }}</text>
        <text v-if="task.pet.notes" class="muted">{{ task.pet.notes }}</text>
        <text class="muted">{{ task.address.area }} {{ task.address.detail }}</text>
        <text v-if="task.address.contact">{{ task.address.contact }} · {{ task.address.phone }}</text>
        <text v-if="task.offer_until" class="muted">请在 {{ dateTime(task.offer_until) }} 前接单</text>
      </view>
      <view v-if="task.refund_pending" class="card">本次服务正在处理退款申请，任务已暂停。</view>
      <template v-else-if="task.status === 'offered'">
        <button class="action" :disabled="busy" @tap="act('accept')">确认接单</button>
        <button class="action secondary" :disabled="busy" @tap="act('reject')">拒绝接单</button>
      </template>
      <template v-else-if="['accepted', 'started'].includes(task.status)">
        <button v-if="task.status === 'accepted'" class="action" :disabled="busy" @tap="act('arrive')">到达签到</button>
        <view class="card">
          <template v-if="task.status === 'started'">
            <text class="label">服务清单</text>
            <checkbox-group @change="selected = $event.detail.value">
              <label v-for="item in task.checklist" :key="item" class="choice">
                <checkbox :value="item" :checked="selected.includes(item)" color="#205b42" />{{ item }}
              </label>
            </checkbox-group>
            <image v-if="photo" class="photo" :src="photo" mode="aspectFill" @tap="preview(photo)" />
            <button class="action secondary" @tap="selectImage">{{ photo ? '更换照片' : '拍照或选择完工照片' }}</button>
          </template>
          <textarea v-model="note" class="field" maxlength="1000" placeholder="填写服务备注或异常说明" />
          <button v-if="task.status === 'started'" class="action" :disabled="busy || !photo || selected.length !== task.checklist.length" @tap="act('finish')">提交完工</button>
          <button class="action secondary" :disabled="busy || !note.trim()" @tap="act('issue')">报告异常</button>
        </view>
      </template>
      <text class="heading">任务记录</text>
      <view v-for="entry in task.logs" :key="entry.id" class="card">
        <view class="row"><text class="label">{{ label(entry.event) }}</text><text class="muted">{{ dateTime(entry.created) }}</text></view>
        <text class="muted">{{ entry.note }}</text>
        <image v-if="entry.photo" class="photo" :src="entry.photo" mode="aspectFill" @tap="preview(entry.photo)" />
      </view>
    </template>
  </view>
</template>
