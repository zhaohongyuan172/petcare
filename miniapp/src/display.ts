const labels: Record<string, string> = {
  pending: '待付款', paid: '已付款', shipped: '已发货', complete: '已完成',
  closed: '已关闭', refunded: '已退款', waiting: '待派单', offered: '待接单', accepted: '已接单',
  started: '服务中', issue: '异常待处理', done: '已完成', cancelled: '已取消',
  assigned: '平台派单', accept: '喂养师已接单', reject: '喂养师拒单', arrive: '已签到',
  finish: '服务已完成', offer_expired: '接单超时', requested: '待审核',
  submitted: '退款处理中', success: '退款成功', rejected: '已驳回', failed: '退款失败',
  open: '待处理', working: '处理中',
}
export const label = (key: string) => labels[key] || key
export const money = (cents: number) => '¥' + (cents / 100).toFixed(2)
export function dateTime(iso: string) {
  const date = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return [pad(date.getMonth() + 1), pad(date.getDate())].join('-') + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
}
export const percentage = (value: number | null) => value === null ? '—' : (value * 100).toFixed(1) + '%'
