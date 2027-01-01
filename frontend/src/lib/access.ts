export const rupees = (amount: number) => `Rs ${amount.toLocaleString('en-PK')}`

export const longDate = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

export const daysLeft = (iso: string, now = Date.now()) =>
  Math.max(0, Math.ceil((new Date(iso).getTime() - now) / 86_400_000))
