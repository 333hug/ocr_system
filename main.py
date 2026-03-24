import os
import shutil
import threading
import queue
import time
from pathlib import Path
from datetime import datetime, timedelta

import psutil
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, FileResponse
from sqlalchemy import create_engine, Column, Integer, String, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt
import secrets
# ==================== 1. 基础配置 ====================
SECRET_KEY = secrets.token_hex(32)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 30  # 30天
os.makedirs("static/uploads", exist_ok=True)
os.makedirs("static/outputs", exist_ok=True)
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# ==================== 2. 数据库配置 ====================
SQLALCHEMY_DATABASE_URL = "sqlite:///./ocr_system.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)
    # 新增：记录当前合法的 token 签名
    current_token = Column(String, nullable=True)

class OCRTask(Base):
    __tablename__ = "ocr_tasks"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True)
    filename = Column(String)
    pdf_path = Column(String)
    md_url = Column(String)       # 相对路径用于前端下载/预览
    status = Column(String, default="pending") # pending, processing, completed, failed
    created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ==================== 3. 认证模块 ====================
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/login")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta if expires_delta else timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(status_code=401, detail="认证失败，请重新登录")
    expired_exception = HTTPException(status_code=401, detail="您的账号已在其他地方登录，请重新登录")
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None: raise credentials_exception
    except JWTError:
        raise credentials_exception
        
    user = db.query(User).filter(User.username == username).first()
    if user is None: raise credentials_exception
    
    # 核心修改：如果当前 Token 不等于数据库存的最新 Token，说明被后来者挤掉了
    if user.current_token != token:
        raise expired_exception
        
    return user

# ==================== 4. 后台任务队列与OCR处理 ====================
# 全局任务队列
task_queue = queue.Queue()

def ocr_worker():
    print("🚀 OCR Worker 线程启动中，正在加载 PaddleOCR 模型...")
    from paddleocr import PPStructureV3
    # 全局唯一实例，防止并发爆内存
    pipeline = PPStructureV3()
    print("✅ PaddleOCR 模型加载完毕，等待任务...")
    
    while True:
        task_info = task_queue.get()
        if task_info is None: break
        
        task_id, file_path, output_dir, user_id = task_info
        db = SessionLocal()
        try:
            # 更新状态为处理中
            task = db.query(OCRTask).filter(OCRTask.id == task_id).first()
            task.status = "processing"
            db.commit()
            
            # 开始推理
            output = pipeline.predict(input=file_path)
            
            # 收集 Markdown 结果 (适配新版 API)
            markdown_list = []
            markdown_images =[]
            for res in output:
                md_info = res.markdown
                markdown_list.append(md_info)
                markdown_images.append(md_info.get("markdown_images", {}))
            
            markdown_texts = pipeline.concatenate_markdown_pages(markdown_list)
            
            # 获取实际要保存的文本字符串
            final_text = markdown_texts["markdown_texts"] if isinstance(markdown_texts, dict) else markdown_texts
            
            # 保存到输出目录
            base_name = Path(file_path).stem
            md_file_path = Path(output_dir) / f"{base_name}.md"
            md_file_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(md_file_path, "w", encoding="utf-8") as f:
                f.write(final_text)
                
            # 保存图片
            for item in markdown_images:
                if item:
                    for img_path, image in item.items():
                        img_full_path = Path(output_dir) / img_path
                        img_full_path.parent.mkdir(parents=True, exist_ok=True)
                        image.save(img_full_path)
            
            # 更新数据库状态
            task = db.query(OCRTask).filter(OCRTask.id == task_id).first()
            task.status = "completed"
            task.md_url = f"/static/outputs/{user_id}/{task_id}/{base_name}.md"
            db.commit()
            
        except Exception as e:
            print(f"❌ 任务 {task_id} 失败: {e}")
            task = db.query(OCRTask).filter(OCRTask.id == task_id).first()
            task.status = "failed"
            db.commit()
        finally:
            db.close()
            task_queue.task_done()

# 启动后台独立 Worker 线程
threading.Thread(target=ocr_worker, daemon=True).start()

# ==================== 5. FastAPI 接口 ====================
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


@app.get("/", response_class=HTMLResponse)
async def index():
    return FileResponse("templates/index.html")

# 接口：系统监控
@app.get("/api/monitor")
def get_monitor():
    return {
        "cpu": psutil.cpu_percent(interval=None),
        "ram": psutil.virtual_memory().percent,
        "queue_size": task_queue.qsize()
    }

# 接口：注册
@app.post("/api/register")
def register(
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    # 1. 判断用户是否存在
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=400, detail="用户名已存在")

    # 2. 创建用户
    user = User(
        username=username,
        password_hash=get_password_hash(password)
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # 3. 直接生成 token（相当于自动登录）
    access_token = create_access_token(data={"sub": user.username})

    # 4. 写入 current_token（保持你现有逻辑一致）
    user.current_token = access_token
    db.commit()

    # 5. 返回和 login 一样的结构
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "username": user.username,
        "msg": "注册并登录成功"
    }

# 接口：登录
@app.post("/api/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="用户名或密码错误")
    
    access_token = create_access_token(data={"sub": user.username})
    
    # 新增：登录时覆盖数据库中的 current_token
    user.current_token = access_token
    db.commit()
    
    return {"access_token": access_token, "token_type": "bearer", "username": user.username}


# 接口：获取任务列表
@app.get("/api/tasks")
def get_tasks(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tasks = db.query(OCRTask).filter(OCRTask.user_id == current_user.id).order_by(OCRTask.created_at.desc()).all()
    return tasks

# 接口：上传PDF任务
@app.post("/api/upload")
async def upload_pdf(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件格式: {ext}")
    
    # 保存PDF
    user_upload_dir = f"static/uploads/{current_user.id}"
    os.makedirs(user_upload_dir, exist_ok=True)
    pdf_path = f"{user_upload_dir}/{file.filename}"
    
    with open(pdf_path, "wb+") as f:
        shutil.copyfileobj(file.file, f)
        
    # 创建任务
    task = OCRTask(user_id=current_user.id, filename=file.filename, pdf_path=pdf_path)
    db.add(task)
    db.commit()
    db.refresh(task)
    
    # 丢入队列排队
    output_dir = f"static/outputs/{current_user.id}/{task.id}"
    task_queue.put((task.id, pdf_path, output_dir, current_user.id))
    
    return {"msg": "上传成功，已加入排队", "task_id": task.id}

# 接口：获取预览的MD内容
@app.get("/api/preview/{task_id}")
def preview_md(task_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = db.query(OCRTask).filter(OCRTask.id == task_id, OCRTask.user_id == current_user.id).first()
    if not task or task.status != "completed" or not task.md_url:
        raise HTTPException(status_code=404, detail="文件未找到或未完成转换")
    
    file_real_path = task.md_url.lstrip("/")
    if os.path.exists(file_real_path):
        with open(file_real_path, "r", encoding="utf-8") as f:
            content = f.read()
            # 修复 markdown 中图片的相对路径，使其能在网页中正确预览
            base_img_url = os.path.dirname(task.md_url) + "/"
            content = content.replace("![](crop_images", f"![]({base_img_url}crop_images")
            return {"content": content}
    return {"content": "文件不存在"}