import React from 'react'
import {Slot} from '@radix-ui/react-slot'
import {cva} from 'class-variance-authority'
import {clsx} from 'clsx'
import {twMerge} from 'tailwind-merge'

const variants = cva('button', {variants: {variant: {default: 'button-primary', outline: 'button-outline'}},
  defaultVariants: {variant: 'default'}})

export function Button({className, variant, asChild = false, type = 'button', ...props}) {
  const Component = asChild ? Slot : 'button'
  return <Component type={asChild ? undefined : type} className={twMerge(clsx(variants({variant}), className))} {...props}/>
}
