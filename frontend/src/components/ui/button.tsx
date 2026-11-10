import { Slot } from 'radix-ui'
import { forwardRef, type ButtonHTMLAttributes } from 'react'

import { cn } from '@/lib/utils'

type Variant = 'primary' | 'secondary' | 'ghost' | 'outline' | 'danger' | 'link'
type Size = 'sm' | 'md' | 'lg' | 'icon' | 'icon-sm'

// One filled primary per screen, primary by inversion (ink on the ground's opposite), never a hue.
const variants: Record<Variant, string> = {
  primary: 'bg-accent text-accent-fg hover:opacity-90 active:opacity-80',
  secondary: 'bg-bg-raised text-fg hover:bg-line-strong/70 active:bg-line-strong',
  outline: 'border border-line-strong text-fg hover:border-fg-subtle hover:bg-bg-sunken active:bg-bg-raised',
  ghost: 'text-fg-muted hover:bg-bg-sunken hover:text-fg active:bg-bg-raised',
  danger: 'bg-negative text-white hover:opacity-90 active:opacity-80 dark:text-bg',
  link: 'h-auto rounded-none px-0 text-fg underline decoration-line-strong underline-offset-4 hover:decoration-fg',
}

const sizes: Record<Size, string> = {
  sm: 'h-8 px-3 text-[13px] gap-1.5 rounded-full',
  md: 'h-9 px-4 text-sm gap-2 rounded-full',
  lg: 'h-11 px-6 text-base gap-2 rounded-full',
  icon: 'h-9 w-9 rounded-full',
  'icon-sm': 'h-8 w-8 rounded-full',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  asChild?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'secondary', size = 'md', asChild, type = 'button', ...props }, ref) => {
    const Comp = asChild ? Slot.Root : 'button'
    return (
      <Comp
        ref={ref}
        type={asChild ? undefined : type}
        className={cn(
          'inline-flex shrink-0 items-center justify-center font-medium whitespace-nowrap transition-[background-color,border-color,opacity,color] duration-150 select-none disabled:pointer-events-none disabled:opacity-45',
          sizes[size],
          variants[variant],
          className,
        )}
        {...props}
      />
    )
  },
)
Button.displayName = 'Button'
