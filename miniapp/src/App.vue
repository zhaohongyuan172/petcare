<script lang="ts">
export default {
  name: 'PetCareApp',
}
</script>

<style>
page { background: #f8f5ec; color: #20372a; font-size: 30rpx; line-height: 1.5; }
button::after { border: 0; }
.page { margin: 0 auto; max-width: 760px; padding: 36rpx 32rpx 68rpx; box-sizing: border-box; }
.hero { background: #174f38; color: #fcf9ed; padding: 44rpx 36rpx; border-radius: 30rpx; margin-bottom: 36rpx; }
.hero .muted { color: #e3eee1; }
.title { display: block; font-size: 50rpx; font-weight: 750; line-height: 1.16; margin-bottom: 14rpx; }
.heading { display: block; font-size: 37rpx; font-weight: 700; margin: 30rpx 0 16rpx; }
.card { background: #fffdf8; border: 1px solid #e9e7db; border-radius: 23rpx; padding: 26rpx; margin: 17rpx 0; }
.soft { background: #eef2e9; }
.muted { color: #546659; font-size: 26rpx; }
.error { color: #983b28; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 16rpx; }
.stack { display: flex; flex-direction: column; gap: 12rpx; }
.label { display: block; font-weight: 650; }
.tag { display: inline-block; border-radius: 100rpx; padding: 5rpx 16rpx; background: #e8efe4; color: #295740; font-size: 24rpx; white-space: nowrap; }
.money { font-weight: 750; color: #165038; white-space: nowrap; }
.field { display: block; box-sizing: border-box; width: 100%; min-height: 76rpx; border-radius: 14rpx; margin: 8rpx 0; background: #f1f0e7; padding: 14rpx 20rpx; color: #20372a; }
textarea.field { min-height: 145rpx; }
.action { box-sizing: border-box; width: 100%; min-height: 78rpx; margin: 14rpx 0 0; padding: 14rpx 22rpx; display: block; color: #fffdf8; background: #205b42; border-radius: 15rpx; font-size: 29rpx; line-height: 1.55; }
.action.secondary { color: #214c39; background: #e6eee2; }
.action[disabled] { opacity: .55; color: #fff; background: #4c6858; }
.product-image { width: 100%; height: 290rpx; display: block; border-radius: 16rpx; margin-bottom: 15rpx; }
.photo { width: 100%; height: 330rpx; display: block; border-radius: 16rpx; margin-top: 12rpx; }
.banner { width: 100%; height: 245rpx; display: block; border-radius: 20rpx; }
.banner-swipe { height: 245rpx; margin-bottom: 20rpx; }
.rule { border-top: 1px solid #e9e7db; padding-top: 14rpx; margin-top: 14rpx; }
.choice { display: block; padding: 14rpx 0; }
</style>
