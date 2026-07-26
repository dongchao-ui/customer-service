# 美妆售前客服 Agent 平台

这是一个从需求文档落地的可运行 MVP，包含：

- FastAPI 后端
- SQLite 数据库和模拟美妆商品库
- DeepSeek Chat Completions 接入
- Agent 工具调用流程
- RAG/知识库检索
- 图片分析 mock/可替换接口
- 顾客聊天页
- Agent 决策面板
- 商品库查看页
- 客服工作台和人工回复

## 启动后端

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

把 DeepSeek API key 填入 `backend/.env`：

```env
DEEPSEEK_API_KEY=你的 DeepSeek API key
DEEPSEEK_MODEL=deepseek-v4-flash
```

如果 key 未配置或接口异常，系统会自动转人工。

默认 SQLite 数据库会保存在：

```text
C:\beauty_agent_data\beauty_agent.sqlite3
```

这样可以避开部分 Windows 中文用户名路径下 SQLite 无法打开数据库文件的问题。

## 启动前端

```powershell
cd frontend
npm install
npm run dev
```

访问：

```text
http://127.0.0.1:5173
```

## 建议演示话术

- 我是混油皮，黄二白，想选一个通勤粉底。
- 这款现在有优惠吗？
- 我皮肤有点敏感，可以用精华吗？
- 我上传一张手腕照，帮我看看适合哪个色号。
- 太贵了，有没有更合适的选择？
- 我想转人工。
