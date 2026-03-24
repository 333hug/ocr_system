# 📄 OCR Document Processing System (FastAPI + PaddleOCR VibeCoding)

一个基于 **FastAPI** 构建的智能 OCR 文档处理系统，支持多用户管理、异步任务队列、高精度版面识别（PaddleOCR PPStructureV3），并可将文档自动转换为结构化 **Markdown**，支持在线预览与下载。

---
![页面展示图](./1.png)
## 🚀 项目特点

* 📂 **多格式文件支持**：PDF / 图片（JPG / PNG / WEBP 等）
* ⚡ **异步任务队列**：上传即返回，后台自动处理（Queue + Threading）
* 🧠 **高精度 OCR**：基于 PaddleOCR PPStructureV3（结构化识别）
* 👤 **多用户隔离**：每个用户仅能访问自己的任务
* 📊 **系统监控**：CPU / 内存 / 队列状态实时查看
* 📝 **Markdown 输出**：自动生成结构化文档 + 图片
* 🖼️ **在线预览**：支持 Markdown 渲染查看结果

---

## 🛠️ 技术栈

| 模块     | 技术                          |
| ------ | --------------------------- |
| 后端框架   | FastAPI                     |
| 数据库    | SQLite + SQLAlchemy         |
| OCR 引擎 | PaddleOCR (PPStructureV3)   |
| 任务队列   | Python Queue + Threading    |
| 认证机制   | JWT + OAuth2                |
| 前端     | Jinja2 + HTML               |
| 系统监控   | psutil                      |
| 文件处理   | FFmpeg（可选）、Pillow、Soundfile |


## 📦 快速开始

### 1️⃣ 安装依赖

建议使用虚拟环境：

```bash
pip install -r requirements.txt
```

---

### 2️⃣ 启动服务

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 
```

访问：

```text
http://localhost:8000
```

### 🔍 OCR 处理流程

```text
上传文件
   ↓
加入任务队列
   ↓
后台 Worker 处理
   ↓
PaddleOCR 结构化识别
   ↓
生成 Markdown + 图片
   ↓
存储结果路径
```

## 🚀 部署与运行指南

---

## ⚙️ Systemd 后台运行（推荐）

为了实现服务**开机自启 + 守护进程运行**，可以使用 `systemd` 管理服务。

---

### 📄 1️⃣ 创建服务配置文件

路径：

```bash
/etc/systemd/system/ocr.service
```

内容如下：

```ini
[Unit]
Description=PaddleOCR FastAPI Server
# 网络服务启动后再启动
After=network.target

[Service]
User=ubuntu

# 工作目录
WorkingDirectory=/home/ubuntu/gjl/ocr_system

# 启动命令
ExecStart=/home/ubuntu/miniconda3/envs/ocr/bin/uvicorn main:app --host 0.0.0.0 --port 12333

# 异常自动重启
Restart=always
RestartSec=5

# 日志实时输出
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

---

### 🛠️ 2️⃣ 常用操作命令

#### 🔄 重新加载配置

```bash
sudo systemctl daemon-reload
```

#### ▶️ 启动服务

```bash
sudo systemctl start ocr.service
```

#### 🔁 重启服务

```bash
sudo systemctl restart ocr.service
```

#### 📜 查看日志（实时）

```bash
journalctl -u ocr.service -f
```

#### ⏹️ 停止服务（临时）

```bash
sudo systemctl stop ocr.service
```

#### 🚫 禁止开机自启（彻底关闭）

```bash
sudo systemctl stop ocr.service
sudo systemctl disable ocr.service
```

#### ✅ 设置开机自启

```bash
sudo systemctl enable ocr.service
```

---

## 🧹 输出文件管理

* OCR 结果默认保存在：

```bash
static/outputs/
```

⚠️ 建议定期清理该目录，避免磁盘占满。




