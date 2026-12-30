// Design pilot 30 Dec 2026: Lucide (ISC) named imports, tree-shaken.
// Same Icon/IconName API as the hand-drawn set it replaces; decorative
// (aria-hidden), labels stay text. Category emoji kept (user data).
import {
  ArrowDown, ArrowUp, BarChart3, CheckCircle2, ChevronDown, ChevronRight,
  Eye, EyeOff, FlaskConical, Home, Info, Lock, Monitor, Moon, Pencil, Plus,
  ReceiptText, Rocket, Search, SlidersHorizontal, Sprout, Sun, Trash2,
  Wallet, XCircle, TriangleAlert, CalendarClock, ArrowLeftRight,
  TrendingUp, Target, PieChart, ShieldCheck, Layers, Settings,
  PiggyBank, Landmark, Coins, ChartColumn, HeartPulse, ListChecks,
  Baby, Car, ShoppingCart, ShoppingBag, Zap, GraduationCap,
  Utensils, Clapperboard, Heart, Plane, ReceiptText as Receipt,
  type LucideIcon,
} from 'lucide-react'

const P = {
  home: Home,
  budget: BarChart3,
  transactions: ReceiptText,
  // Tab 'settings' labelnya Dompet sejak nav v3 (Fase 1).
  settings: Wallet,
  wallet: Wallet,
  perjalanan: Sprout,
  analytics: ChartColumn,
  sliders: SlidersHorizontal,
  sprout: Sprout,
  eye: Eye,
  eyeOff: EyeOff,
  sun: Sun,
  monitor: Monitor,
  moon: Moon,
  flask: FlaskConical,
  rocket: Rocket,
  check: CheckCircle2,
  x: XCircle,
  info: Info,
  up: ArrowUp,
  down: ArrowDown,
  lock: Lock,
  trash: Trash2,
  pencil: Pencil,
  plus: Plus,
  chevronRight: ChevronRight,
  chevronDown: ChevronDown,
  search: Search,
  alert: TriangleAlert,
  calendar: CalendarClock,
  flow: ArrowLeftRight,
  trending: TrendingUp,
  target: Target,
  pie: PieChart,
  shield: ShieldCheck,
  layers: Layers,
  gear: Settings,
  piggy: PiggyBank,
  landmark: Landmark,
  coins: Coins,
  chart: ChartColumn,
  health: HeartPulse,
  list: ListChecks,
  baby: Baby,
  car: Car,
  cart: ShoppingCart,
  bag: ShoppingBag,
  zap: Zap,
  graduation: GraduationCap,
  utensils: Utensils,
  clapper: Clapperboard,
  heart: Heart,
  plane: Plane,
  receipt: Receipt,
} satisfies Record<string, LucideIcon>

export type IconName = keyof typeof P
export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  const Cmp = P[name]
  return (
    <Cmp size={size} strokeWidth={1.8} aria-hidden="true" focusable="false"
      className="pl-icon" data-icon={name} />
  )
}
