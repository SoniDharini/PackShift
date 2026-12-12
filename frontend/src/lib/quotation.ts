export interface QuotationInput {
  productName: string
  quantity: string
  material: string
  inside: string
  outside: string
  fragility: 'low' | 'medium' | 'high'
}

type Translate = (key: string, values?: Record<string, string>) => string

/**
 * The message a user can copy and send to a vendor. It states the committed
 * packaging requirement only: no price is suggested and nothing is sent.
 */
export function buildQuotation(input: QuotationInput, t: Translate): string {
  const lines = [
    t('vendors:quotation.greeting', { quantity: input.quantity, packaging: t('vendors:quotation.packaging'), product: input.productName }),
    t('vendors:quotation.material', { material: input.material }),
    t('vendors:quotation.inside', { size: input.inside }),
    t('vendors:quotation.outside', { size: input.outside }),
  ]
  if (input.fragility === 'medium') lines.push(t('vendors:quotation.protectionMedium'))
  if (input.fragility === 'high') lines.push(t('vendors:quotation.protectionHigh'))
  lines.push(t('vendors:quotation.ask'))
  return lines.join('\n')
}
