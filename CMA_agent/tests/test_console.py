from fastapi.testclient import TestClient
from app import ui
from app.main import app


def test_console_authentication_and_tenant_boundary(tmp_path,monkeypatch):
    client=TestClient(app)
    key=tmp_path/"console.access"
    key.write_text("test-operator-access")
    monkeypatch.setattr(ui,"KEY",key)
    monkeypatch.setenv("CMA_MODE","local-secure")
    assert client.get("/api/console/overview").status_code==401
    headers={"Authorization":"Bearer test-operator-access"}
    assert client.post("/api/console/session",headers={**headers,"Origin":"http://untrusted.invalid"}).status_code==403
    assert client.post("/api/console/session",headers=headers).status_code==200
    assert client.get("/api/console/overview?tenant=BANK-002").json()["tenant"]=="BANK-001"
    assert client.post("/api/console/tasks",json={}).status_code==403
    assert client.get("/api/console/approve").status_code==404
    assert client.get("/api/console/tasks?page=0").status_code==422
    assert client.get("/api/console/integrity").json()["valid"]
    monkeypatch.setenv("CMA_MODE","integrated")
    assert client.get("/api/console/audit").status_code==503

def test_loopback_demo_without_key(tmp_path,monkeypatch):
    monkeypatch.setenv("CMA_MODE","local-secure")
    monkeypatch.setenv("CMA_CONSOLE_MODE","loopback-demo")
    monkeypatch.setattr(ui,"KEY",tmp_path/"absent")
    client=TestClient(app,base_url="http://localhost:5173",client=("127.0.0.1",42000))
    origin={"Origin":"http://localhost:5173"}
    overview=client.get("/api/console/overview?tenant=BANK-002")
    assert overview.status_code==200 and overview.json()["tenant"]=="BANK-001"
    assert not client.cookies
    for extra in ({"Host":"untrusted.invalid:5173"},{"X-Forwarded-For":"127.0.0.1"},
                  {"Origin":"http://untrusted.invalid"},{"Sec-Fetch-Site":"cross-site"}):
        assert client.get("/api/console/overview",headers=extra).status_code==403
    remote=TestClient(app,base_url="http://localhost:5173",client=("192.0.2.1",1234))
    assert remote.get("/api/console/overview").status_code==403
    assert client.post("/api/console/tasks",json={}).status_code==403
    task=client.get("/api/console/inputs").json()["samples"]["FULL"]
    task["tenant_id"]="BANK-002"
    assert client.post("/api/console/tasks",json=task,headers=origin).status_code==422
    task["tenant_id"]="BANK-001"
    task["approval"]={"status":"APPROVED"}
    assert client.post("/api/console/tasks",json=task,headers=origin).status_code==422
    assert client.post("/api/console/approve",headers=origin).status_code==404
    assert client.post("/api/console/session",headers=origin).status_code==404
    monkeypatch.setenv("CMA_MODE","integrated")
    assert client.get("/api/console/overview").status_code==503
