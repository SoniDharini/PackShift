import type { PackagingDesign } from '../types/packaging.ts'
import { apiUrl } from './optimiseService.ts'

export type MaterialPreference = 'lowest_cost' | 'most_sustainable' | 'balanced'
export type Compatibility = 'eligible' | 'ineligible' | 'unverified'

interface Axis { length: number; width: number; height: number }

export interface CandidateMaterialInput {
  name: string
  material_category?: 'corrugated_board' | 'paperboard' | 'plastic' | 'molded_pulp' | 'foam' | 'other' | 'unknown'
  thickness_mm?: number
  board_gsm?: number
  price_per_kg_inr?: number
  price_per_box_inr?: number
  conversion_cost_per_box_inr?: number
  ect_value?: number
  ect_unit?: string
}

export interface OptimizationOptions {
  currentMaterial?: string
  currentCost?: number | null
  quantity?: number
  preference?: MaterialPreference
  candidates?: CandidateMaterialInput[]
  minEct?: number | null
}

export interface CostEstimate {
  status: 'estimated' | 'needs_price' | 'below_minimum_order'
  unit_cost_inr: number | null
  order_cost_inr: number | null
  material_weight_kg?: number | null
  breakdown?: Record<string, number | string | null>
  included?: string[]
  not_included?: string[]
  missing: string[]
  message?: string
  pricing_basis: string
}

export interface MaterialView {
  material_id: string
  material_name: string
  material_category: string | null
  found_in_dataset: boolean
  is_current: boolean
  data_status: string | null
  configuration: { ply: number | null; board_gsm: number | null; board_thickness_mm: number | null; outer_mm: Axis | null; internal_mm: Axis; sheet_area_m2: number }
  unit_cost_inr: number | null
  order_cost_inr: number | null
  cost: CostEstimate
  compatibility: { status: Compatibility; label: string; reasons: string[]; limitations: string[]; checks: { check: string; status: string; detail: string }[] }
  explanation?: string
  source: string | null
}

export interface Savings { per_box_inr: number; total_inr: number; percent: number | null; direction: 'decrease' | 'increase' | 'unchanged' }

export interface Benchmark {
  product_name: string
  ply: number | null
  size_mm: Axis
  dimension_basis: string
  price_per_box_inr: number
  pack_quantity: number
  price_note: string | null
  extra_space_percent: number
  source: string | null
  source_url: string | null
  note: string
}

export interface DecisionSummary {
  status: string
  current_cost?: number | null
  recommended_cost?: number | null
  estimated_price_range?: number[] | null
  recommended_material?: string | null
  savings_per_unit?: number | null
  total_savings?: number | null
  current_material?: string | null
  estimated_cost?: number | null
  environmental_advantage?: string | null
  suitability_status?: string | null
  protection_note?: string | null
  reason: string
}

export interface CostResult {
  status: string
  message: string
  baseline: { type: string; cost_per_box_inr: number; label: string } | null
  recommendation: MaterialView | null
  savings: Savings | null
  alternatives: MaterialView[]
  needs_price: MaterialView[]
  needs_confirmation: MaterialView[]
  not_suitable: MaterialView[]
  market_benchmarks: Benchmark[]
  missing_information: string[]
  pricing_note: string
  packaging: { internal_mm: Axis; outer_mm: Axis | null; sheet_area_m2: number; carton_type: string }
  data_sources: { name: string; url?: string; licence?: string; use?: string }[]
  dataset_available: boolean
  warnings: string[]
  research_status?: string
  cost_optimization?: DecisionSummary
}

export interface RecommendationOption {
  labels: string[]
  material_id: string
  material_name: string
  configuration: MaterialView['configuration']
  unit_cost_inr: number | null
  savings: Savings | null
  baseline: CostResult['baseline']
  sustainability_score: number | null
  environmental_benefit: string | null
  compatibility: MaterialView['compatibility']
  pricing_basis: string | null
  explanation: string
  limitations: string[]
}

export interface RecommendationResult {
  status: string
  message: string
  preference: MaterialPreference
  options: RecommendationOption[]
  environmental_alternative?: RecommendationOption | null
  planning_note?: string
  recommendation_method?: string
  research_status?: string
  cost_optimization?: DecisionSummary
  material_optimization?: DecisionSummary
  sources?: string[]
  cost: CostResult
  material: { status: string; message: string; limitations: string[]; scoring: { weights: Record<string, number>; criteria: Record<string, string> } }
  data_sources: CostResult['data_sources']
  dataset_available: boolean
  warnings: string[]
}

export function optimizationRequest(design: PackagingDesign, options: OptimizationOptions = {}) {
  const currentMaterial = options.currentMaterial?.trim() || design.existing?.materialLabel || undefined
  const currentCost = options.currentCost === undefined ? design.existing?.unitCost ?? null : options.currentCost
  return {
    product: {
      name: design.productName,
      category: design.category,
      dimensions_mm: { length: design.product.l, width: design.product.w, height: design.product.h },
      weight_g: design.weight,
      fragility: design.fragility,
      clearance_mm: { length: design.clearance, width: design.clearance, height: design.clearance },
    },
    quantity: options.quantity ?? design.quantity,
    current_packaging: { material_name: currentMaterial ?? null, cost_per_box_inr: currentCost && currentCost > 0 ? currentCost : null },
    selected_material: { name: design.material.name, board_thickness_mm: design.thickness },
    requirements: options.minEct ? { min_ect_value: options.minEct, ect_unit: 'kN/m' } : null,
    candidate_materials: options.candidates ?? [],
    preference: options.preference ?? 'balanced',
    reported_result: {
      internal_mm: { length: design.internal.l, width: design.internal.w, height: design.internal.h },
      outer_mm: { length: design.external.l, width: design.external.w, height: design.external.h },
      sheet_area_m2: design.blankAreaM2,
    },
  }
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(apiUrl(path), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })
  } catch (caught) {
    if (caught instanceof DOMException && caught.name === 'AbortError') throw caught
    throw new Error('We couldn’t reach the optimisation service. Check your connection and try again.')
  }
  const payload = (await response.json().catch(() => null)) as { errors?: { message: string }[] } | null
  if (!response.ok) {
    const message = payload?.errors?.[0]?.message
    throw new Error(response.status === 422 && message ? `Please check your details: ${message}` : message ?? 'The optimisation service is unavailable. Please try again.')
  }
  if (!payload) throw new Error('The optimisation service returned an empty result. Please try again.')
  return payload as T
}

export interface AutoMaterial {
  material_id: string
  material_name: string
  preset_id: 'standard' | 'recycled' | 'insert' | null
  retain_existing?: boolean
  thickness_mm: number | null
  price_per_m2_inr: number | null
  conversion_cost_per_box_inr: number | null
  insert_cost_per_box_inr: number | null
  unit_cost_inr: number | null
  order_cost_inr: number | null
  pricing_basis: string | null
  pricing_method: string | null
  outer_mm?: Axis | null
  sheet_area_m2?: number | null
}

export interface AutoResult {
  status: string
  decision?: string
  message: string
  explanation: string
  cost_status: string
  recommended_material: AutoMaterial | null
  alternative?: AutoMaterial | null
  savings: Savings | null
  extra_cost?: Savings | null
  current_unit_cost_inr?: number | null
  material_reason?: string
  sustainability_status: string
  limitations: string[]
}

export function autoRequest(design: PackagingDesign) {
  return optimizationRequest(design)
}

export async function fetchAutoMaterial(design: PackagingDesign, signal?: AbortSignal) {
  return post<AutoResult>('/api/optimization/auto', optimizationRequest(design), signal)
}

export async function fetchCostOptimization(design: PackagingDesign, options: OptimizationOptions, signal?: AbortSignal) {
  const result = await post<CostResult>('/api/optimization/cost', optimizationRequest(design, options), signal)
  return {
    ...result,
    alternatives: Array.isArray(result.alternatives) ? result.alternatives : [],
    needs_price: Array.isArray(result.needs_price) ? result.needs_price : [],
    needs_confirmation: Array.isArray(result.needs_confirmation) ? result.needs_confirmation : [],
    not_suitable: Array.isArray(result.not_suitable) ? result.not_suitable : [],
    market_benchmarks: Array.isArray(result.market_benchmarks) ? result.market_benchmarks : [],
    missing_information: Array.isArray(result.missing_information) ? result.missing_information : [],
    warnings: Array.isArray(result.warnings) ? result.warnings : [],
    data_sources: Array.isArray(result.data_sources) ? result.data_sources : [],
  }
}

export async function fetchRecommendations(design: PackagingDesign, options: OptimizationOptions, signal?: AbortSignal) {
  const result = await post<RecommendationResult>('/api/optimization/recommendations', optimizationRequest(design, options), signal)
  if (!Array.isArray(result.options) || !result.cost) throw new Error('The material comparison did not return a complete result. Please try again.')
  return result
}
