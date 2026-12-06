"""Run the browser-auth-free BANK-001 demonstration on IPv4 loopback."""
import os
import uvicorn


if __name__=="__main__":
    os.environ["CMA_MODE"]="local-secure"
    os.environ["CMA_CONSOLE_MODE"]="loopback-demo"
    os.environ.setdefault("CMA_DEVELOPMENT_EVIDENCE", "1")
    os.environ.setdefault('CMA_LOCAL_BANK_EVIDENCE_DATASET', 'DEV-CMA-ORIGINAL-RIA')
    os.environ.setdefault('CMA_LOCAL_BANK_EVIDENCE_VERSION', '1.0')
    os.environ.setdefault("HF_HUB_OFFLINE","1")
    uvicorn.run("app.main:app",host="127.0.0.1",port=int(os.getenv("CMA_PORT", "8002")),proxy_headers=False)
