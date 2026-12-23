// Organization: zhanggaoming
// 时间格式化：后端存 UTC（无时区后缀），统一转为北京时间（Asia/Shanghai）24 小时制
export function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  let s = String(dateStr).trim()
  // 无时区后缀则按 UTC 解析，避免被当本地时区（少 8 小时）
  if (!/(z|[+-]\d{2}:?\d{2})$/i.test(s)) {
    s = s.replace(' ', 'T') + 'Z'
  }
  const d = new Date(s)
  if (isNaN(d.getTime())) return String(dateStr)
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(d)
  const g = (t) => (parts.find((p) => p.type === t) || {}).value
  return `${g('year')}/${g('month')}/${g('day')} ${g('hour')}:${g('minute')}:${g('second')}`
}
