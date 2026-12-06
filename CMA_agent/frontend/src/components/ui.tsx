import {Slot} from '@radix-ui/react-slot'
import {cva} from 'class-variance-authority'
import {LoaderCircle,TriangleAlert} from 'lucide-react'
import type {ButtonHTMLAttributes,ReactNode} from 'react'
const variants=cva('btn',{variants:{tone:{primary:'primary',plain:'plain'}},defaultVariants:{tone:'plain'}})
export function Button({asChild,tone,...p}:ButtonHTMLAttributes<HTMLButtonElement>&{asChild?:boolean;tone?:'primary'|'plain'}){const C=asChild?Slot:'button';return <C {...p} className={variants({tone,className:p.className})}/>}
export function Mark(){return <span className="mark" aria-hidden="true"><i/><b/><em/></span>}
export function Badge({value}:{value:string}){return <span className={'badge '+value.toLowerCase().replaceAll(' ','-')}><i/>{value.replaceAll('_',' ')}</span>}
export function Head({title,description,children}:{title:string;description?:string;children?:ReactNode}){return <div className="head"><div><h1>{title}</h1>{description&&<p>{description}</p>}</div>{children}</div>}
export function State({error=false,children}:{error?:boolean;children?:ReactNode}){return <div role="status" className="state">{error?<TriangleAlert size={18}/>:<LoaderCircle size={18} className="spin"/>}{children||(error?'Unable to reach the workspace. Check the backend connection.':'Loading workspace…')}</div>}
