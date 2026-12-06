import axios from 'axios'
import {useQuery} from '@tanstack/react-query'
export const api=axios.create({baseURL:import.meta.env.VITE_API_BASE_URL||'/api/console',withCredentials:true})
export function useData<T>(key:string,interval?:number){return useQuery<T>({queryKey:[key],queryFn:()=>api.get<T>(key).then(r=>r.data),retry:false,refetchInterval:interval})}
export type Summary={received:number;active:number;developer:boolean;tenant:string;avg_ms:number|null;counts:{label:string;n:number}[];states:{status:string;n:number}[];activity:{day:string;n:number}[];pending:number}
export type Row={source:string|null;circular:string|null;regulator:string|null;document_reference:string|null;schema_version:string|null;received_at:string|null;obligation_count:number|null;task_id:string;workflow_id:string;status:string;labels:string[]|null;approval:string|null;stamp:string|null;review_reason:string|null}
export type Page={total:number;items:Row[]}
export type Audit={seq:number;event:{timestamp:string;decision:string;stage:string;task_id:string;workflow_id:string;event_type:string}}
export function date(s:string|null){return s?new Date(s).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'Unavailable'}
export function download(value:unknown,name:string){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)}
