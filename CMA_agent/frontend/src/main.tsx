import ReactDOM from 'react-dom/client'
import {useState,useEffect} from 'react'
import {BrowserRouter,Routes,Route,Navigate} from 'react-router-dom'
import {QueryClient,QueryClientProvider,useQueryClient} from '@tanstack/react-query'
import axios from 'axios'
import {api,useData,type Summary} from './services/api'
import Shell from './layouts/Shell'
import Overview from './pages/Overview'
import {Execution} from './pages/Operations'
import Mapping from './pages/Mapping'
import {Records,Report,AuditPage,Status} from './pages/Records'
import {Mark,Button,State} from './components/ui'
import './style.css'
const client=new QueryClient({defaultOptions:{queries:{staleTime:10000}}})
document.documentElement.dataset.theme=localStorage.getItem('prism-theme')||'light'
function ProtectedLogin(){const qc=useQueryClient();const [key,K]=useState(''),[error,E]=useState('');async function login(code:string){try{await api.post('/session',null,{headers:{Authorization:'Bearer '+code}});K('');E('');await qc.invalidateQueries()}catch{E('Sign-in failed. Check your local workspace access key and backend.')}}
useEffect(()=>{const fragment=new URLSearchParams(location.hash.slice(1));const k=fragment.get('access');if(k){history.replaceState(null,'',location.pathname);login(k)}},[])
return <div className="login"><div className="loginbox"><Mark/><h1>PRISM workspace</h1><p>Sign in to your local compliance console.</p><form onSubmit={e=>{e.preventDefault();login(key)}}><label className="field">Workspace access key<input type="password" autoComplete="off" value={key} onChange={e=>K(e.target.value)} required/></label><Button tone="primary">Open workspace</Button></form>{error&&<p role="alert">{error}</p>}</div></div>}
function App(){const s=useData<Summary>("/overview");if(s.isLoading)return <State/>;if(!s.data){if(axios.isAxiosError(s.error)&&s.error.response?.status===401)return <ProtectedLogin/>;return <div className="login"><State error/><Button onClick={()=>s.refetch()}>Reconnect</Button></div>}
return <Routes><Route element={<Shell/>}><Route index element={<Overview/>}/><Route path="mapping" element={<Mapping/>}/><Route path="developer" element={<Navigate to="/mapping" replace/>}/><Route path="execution" element={<Execution/>}/><Route path="history" element={<Records/>}/><Route path="review" element={<Records review/>}/><Route path="audit" element={<AuditPage/>}/><Route path="status" element={<Status/>}/><Route path="report/:id" element={<Report/>}/></Route></Routes>}
ReactDOM.createRoot(document.getElementById('root')!).render(<QueryClientProvider client={client}><BrowserRouter><App/></BrowserRouter></QueryClientProvider>)

