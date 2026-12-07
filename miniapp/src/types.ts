export interface Session { token: string; name: string; sitter: boolean }
export interface Pet { id: number; name: string; species: string; notes: string }
export interface Address { id: number; contact: string; phone: string; area: string; detail: string }
export interface Service { id: number; name: string; description: string; price: number; checklist: string[] }
export interface Slot { id: number; service: number; area: string; starts: string; ends: string; remaining: number }
export interface Sku { id: number; label: string; price: number; stock: number }
export interface Product { id: number; name: string; description: string; image_url: string; category: string; skus: Sku[] }
export interface Banner { id: number; title: string; image_url: string; placement: 'carousel' | 'ad'; service: number | null; product: number | null }
export interface Log { id: number; event: string; note: string; checklist: string[]; photo: string; created: string }
export interface Visit {
  id: number; starts: string; ends: string; status: string; cost: number; checklist: string[]
  offer_until: string | null; refund_pending: boolean; logs: Log[]
}
export interface Task extends Visit {
  title: string; order_number: string; pet: Omit<Pet, 'id'>; address: Partial<Address>
}
export interface Refund { number: string; visit: number | null; amount: number; reason: string; status: string; decision_note: string }
export interface Review { rating: number; comment: string }
export interface OrderSummary { number: string; kind: 'care' | 'shop'; status: string; title: string; total: number; created: string }
export interface Order extends OrderSummary {
  address: Address; pet: Partial<Pet>; carrier: string; tracking: string; quantity: number
  expires: string; visits: Visit[]; refunds: Refund[]; review: Review | null
}
export interface Ticket { id: number; subject: string; description: string; resolution: string; status: string }
export interface Metrics {
  accepted: number; completed: number; punctual_rate: number | null; issue_rate: number | null
}
export type Selection = { kind: 'care'; address: number; pet: number; slots: number[] }
  | { kind: 'shop'; address: number; sku: number; quantity: number }
export interface Payment {
  mode: 'demo' | 'wechat'
  parameters?: { timeStamp: string; nonceStr: string; package: string; signType: 'RSA'; paySign: string }
}
