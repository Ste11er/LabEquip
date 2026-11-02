# 实验室设备预约

多实验室设备统一查询与分时预约项目，前端采用 Vue 3、TypeScript、Vite 和 Element Plus，后端采用 C++20 和 Drogon，数据库选用 PostgreSQL。

## 目录

```text
EXP/
├── frontend/
│   ├── src/
│   │   ├── api/         # HTTP 请求
│   │   ├── styles/      # 公共样式
│   │   ├── types/       # 接口数据类型
│   │   └── views/       # 页面
│   ├── package.json
│   └── vite.config.ts
├── backend/
│   ├── src/
│   │   ├── controllers/ # HTTP 路由与响应
│   │   └── main.cc      # 服务入口
│   ├── CMakeLists.txt
│   └── CMakePresets.json
├── md/                 # 实验报告 Markdown
└── compose.yaml        # PostgreSQL 开发环境
```

前端按页面、请求和数据类型组织。后端随着业务加入服务与数据库访问代码；业务规则放在服务中，控制器负责读取请求和构造响应。

## 本地开发

需要 Node.js 22.12+、npm、CMake 3.24+、支持 C++20 的编译器及 Git。以下 CMake 预设面向 Linux，也可在 Windows 的 WSL 中使用。首次配置需要联网下载固定版本 Drogon 及其 Trantor 子模块。

Drogon 所需系统开发库包括 OpenSSL、JsonCpp、UUID、zlib 和 PostgreSQL 的 libpq。Ubuntu/Debian 可安装：

```bash
sudo apt install build-essential cmake git pkg-config libssl-dev libjsoncpp-dev uuid-dev zlib1g-dev libpq-dev
```

在 `EXP/backend` 中启动后端：

```bash
cmake --preset dev
cmake --build --preset dev --parallel 2
./build/dev/lab_backend
```

后端监听 `http://127.0.0.1:8080`。健康检查：

```bash
curl http://127.0.0.1:8080/api/health
```

返回：

```json
{"service":"lab-equipment-api","status":"ok"}
```

在另一个终端进入 `EXP/frontend`：

```bash
npm ci
npm run dev
```

访问 `http://127.0.0.1:5173`。开发服务器将 `/api` 请求转发到后端。需要调整后端地址时，将前端 `.env.example` 复制为 `.env.local` 后修改 `API_PROXY_TARGET`。

## 数据库

安装 Docker Compose 插件后，在 `EXP` 中运行：

```bash
cp .env.example .env
docker compose up -d database
```

数据库名 `lab_equipment`，开发账号 `lab_dev`，密码见 `.env`，端口为 `127.0.0.1:5432`。数据保存在 Compose 卷中。停止服务使用 `docker compose stop`。

当前健康检查只表示 HTTP 服务正常。数据库表与业务连接随设备、资格和预约功能加入。

## 检查与构建

在 `frontend` 中执行：

```bash
npm run typecheck
npm run format:check
npm run build
```

`npm run format` 统一前端格式；C++ 格式约定见 `backend/.clang-format`。前端构建产物位于 `frontend/dist`。`npm run preview` 仅预览静态构建，前后端联调使用 `npm run dev`。

## 协作约定

前后端共同维护接口路径、请求参数、响应字段和错误状态；业务接口统一使用 `/api` 前缀。提交前完成相关构建检查，数据库密码及本地配置保存在忽略的环境文件中。新增预约功能时，重点验证使用资格与重叠时段的处理。
