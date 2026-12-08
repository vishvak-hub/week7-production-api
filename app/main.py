import asyncio

from celery.result import AsyncResult
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select, text
from starlette.concurrency import run_in_threadpool

from app.celery_app import celery
from app.db import SessionLocal
from app.deps import CurrentUser, get_current_user, get_tenant_db, require_role
from app.emailer import send_welcome_email
from app.llm import ask_llm, llm_ping
from app.logging_mw import LoggingMiddleware
from app.models import Chat, Document, User
from app.security import create_access_token, hash_password, verify_password
from app.tasks import reindex_tenant

app = FastAPI(title="Week 7 Production AI API")
app.add_middleware(LoggingMiddleware)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tenant_id: int
    title: str
    indexed: bool


class DocumentIn(BaseModel):
    title: str
    content: str = ""


class ChatIn(BaseModel):
    question: str


class UserIn(BaseModel):
    username: str
    password: str
    email: str
    role: str = "user"


# ---------------- Task 1 ----------------
@app.post("/login")
async def login(form: OAuth2PasswordRequestForm = Depends()):
    async with SessionLocal() as s:
        user = (await s.execute(select(User).where(User.username == form.username))).scalar_one_or_none()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Incorrect username or password")
    token = create_access_token(str(user.id), user.tenant_id, user.role, user.username)
    return {"access_token": token, "token_type": "bearer"}


@app.get("/me")
async def me(user: CurrentUser = Depends(get_current_user)):
    return user


@app.get("/documents", response_model=list[DocumentOut])
async def list_documents(user: CurrentUser = Depends(get_current_user),
                         db=Depends(get_tenant_db)):
    q = select(Document).where(Document.tenant_id == user.tenant_id).order_by(Document.id)
    return (await db.execute(q)).scalars().all()


@app.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document(doc_id: int, user: CurrentUser = Depends(get_current_user),
                       db=Depends(get_tenant_db)):
    q = select(Document).where(Document.id == doc_id, Document.tenant_id == user.tenant_id)
    doc = (await db.execute(q)).scalar_one_or_none()
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@app.post("/documents", response_model=DocumentOut, status_code=201)
async def create_document(body: DocumentIn, user: CurrentUser = Depends(get_current_user),
                          db=Depends(get_tenant_db)):
    doc = Document(tenant_id=user.tenant_id, title=body.title, content=body.content)
    db.add(doc)
    await db.flush()
    return doc


@app.delete("/documents/{doc_id}", status_code=204)
async def delete_document(doc_id: int, admin: CurrentUser = Depends(require_role("admin")),
                          db=Depends(get_tenant_db)):
    res = await db.execute(delete(Document).where(Document.id == doc_id,
                                                  Document.tenant_id == admin.tenant_id))
    if res.rowcount == 0:
        raise HTTPException(404, "Document not found")


# ---------------- Task 2 ----------------
@app.post("/chat")
async def chat(body: ChatIn, user: CurrentUser = Depends(get_current_user),
               db=Depends(get_tenant_db)):
    rows = (await db.execute(
        select(Document.title, Document.content)
        .where(Document.tenant_id == user.tenant_id).limit(3))).all()
    context = "\n".join(f"- {r.title}: {r.content}" for r in rows)
    answer = await ask_llm(body.question, context)
    db.add(Chat(tenant_id=user.tenant_id, user_id=user.id,
                question=body.question, answer=answer))
    return {"answer": answer}


@app.post("/users", status_code=201)
async def create_user(body: UserIn, bg: BackgroundTasks,
                      admin: CurrentUser = Depends(require_role("admin")),
                      db=Depends(get_tenant_db)):
    exists = (await db.execute(select(User.id).where(User.username == body.username))).first()
    if exists:
        raise HTTPException(409, "Username already exists")
    user = User(tenant_id=admin.tenant_id, username=body.username,
                password_hash=hash_password(body.password), role=body.role, email=body.email)
    db.add(user)
    await db.flush()
    bg.add_task(send_welcome_email, body.email, body.username)   # runs after the response
    return {"id": user.id, "username": user.username, "tenant_id": user.tenant_id}


@app.post("/reindex", status_code=202)
async def reindex(admin: CurrentUser = Depends(require_role("admin"))):
    job = await run_in_threadpool(reindex_tenant.delay, admin.tenant_id)  # .delay is blocking
    return {"task_id": job.id, "status": "queued"}


@app.get("/reindex/{task_id}")
async def reindex_status(task_id: str, admin: CurrentUser = Depends(require_role("admin"))):
    r = AsyncResult(task_id, app=celery)
    return {"state": r.state, "result": r.result if r.ready() else None}


@app.get("/health")
async def health():
    checks = {"db": "ok", "llm": "ok"}
    try:
        async def ping_db():
            async with SessionLocal() as s:
                await s.execute(text("SELECT 1"))
        await asyncio.wait_for(ping_db(), timeout=5)
    except Exception:
        checks["db"] = "down"
    if not await llm_ping():
        checks["llm"] = "down"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "degraded", **checks},
                        status_code=200 if ok else 503)
