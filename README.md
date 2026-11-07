# 实验室与设备管理系统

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

前端采用白底、黑色标题、亮蓝强调和细分隔线。电脑端通过左侧导航切换资源、个人预约及账户；手机端使用底部导航，并提供预约快捷入口。管理员的第二入口为所属实验室。资源按纵向列表展示，可切换全部、实验室或设备；个人预约在电脑上展示表格，在手机上展示卡片。

## 本地开发

需要 Node.js 22.12+、npm、CMake 3.24+、支持 C++20 的编译器及 Git。以下 CMake 预设面向 Linux，也可在 Windows 的 WSL 中使用。首次配置需要联网下载固定版本 Drogon 及其 Trantor 子模块。

Drogon 所需系统开发库包括 OpenSSL、JsonCpp、UUID、zlib 和 PostgreSQL 的 libpq。Ubuntu/Debian 可安装：

```bash
sudo apt install build-essential cmake git pkg-config libssl-dev libjsoncpp-dev uuid-dev zlib1g-dev libpq-dev
```

在 `EXP/backend` 中启动后端：

```bash
set -a
source ../.env
set +a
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

在 `.env` 中填写随机生成的 `LAB_AUTH_SECRET`（可运行 `openssl rand -hex 32` 生成）。该值由后端和本机认证适配服务共享，不填写到前端环境变量。

新数据库首次初始化会执行 `database/schema.sql`。已有数据库需在 `EXP` 中应用最新结构；结构更新保留已有实验室及管理关系，补充资源资料、使用条件、按日期的开放安排和预约占用表：

```bash
set -a
source .env
set +a
psql "$LAB_DATABASE_URL" -v ON_ERROR_STOP=1 -f database/schema.sql
```

健康检查只表示 HTTP 服务正常；学生登录还需要 PostgreSQL 和本机认证适配服务均可用。

## 学生登录

在 `EXP` 中安装固定版本的 ZZU.Py，要求 Python 3.11+：

```bash
python3 -m venv auth-adapter/.venv
auth-adapter/.venv/bin/pip install -r auth-adapter/requirements.txt
```

在独立终端中从 `EXP` 启动认证适配服务：

```bash
set -a
source .env
set +a
auth-adapter/.venv/bin/python auth-adapter/service.py
```

适配服务监听 `127.0.0.1:8081`，只接受携带共享密钥的内部请求。浏览器通过 C++ 后端提交学生账号和密码；需要短信验证时显示验证码表单。验证码失败或过期后重新登录，返回账号登录会清理等待中的验证。

认证成功后，后端按校园返回的学号创建或更新 PostgreSQL 学生记录，再建立本地会话。页面刷新通过 `/api/auth/me` 恢复显示；退出会清除会话，旧会话不能继续读取身份。会话空闲 1 小时过期，后端重启后需重新登录。

校园密码不写入数据库、文件或浏览器存储，等待短信期间仅由认证适配客户端在内存中保留，最长 5 分钟，完成、取消或过期即关闭客户端。校园令牌不返回浏览器。本地会话使用 HttpOnly、SameSite=Strict Cookie；当前启动配置仅用于本机 HTTP 开发，公开部署时需配置 HTTPS 与 Secure Cookie。

首次使用真实账号需人工验证：有效学生账号登录、短信二次验证（如要求）、刷新后仍可识别身份、重复登录对应同一本地学生记录、退出后身份接口返回 401。请勿将真实账号密码或验证码写入测试文件、日志或提交记录。

## 教师与管理员登录

PB-01 使用数据库预建的本地账号。先按“数据库”部分应用 `schema.sql` 并加载 `.env`，再从 `EXP` 中运行账号预建工具：

```bash
python3 database/create_local_account.py --account teacher01 --name '教师姓名' --role teacher
```

工具交互式输入并确认密码，不接受命令行密码参数。数据库仅保存随机盐和 PBKDF2-HMAC-SHA256 摘要（600000 次迭代）；摘要在 C++ 后端通过 OpenSSL 验证，密码不写入 SQL。工具要求密码长度为 8—1024 个 UTF-8 字节，账号重复时拒绝覆盖。

管理员的管理范围使用已存在的实验室编号配置。例如，在开发数据库登记一个实验室后创建管理员：

```bash
psql "$LAB_DATABASE_URL" -v ON_ERROR_STOP=1 -c "INSERT INTO laboratories(code,name) VALUES ('LAB-001','教学实验室');"
python3 database/create_local_account.py --account admin01 --name '管理员姓名' --role administrator --lab LAB-001
```

多个实验室重复传入 `--lab`。实验室编号不存在时，整笔账号创建事务回滚；不指定实验室的管理员可以登录，但管理列表为空，不具备其他实验室的管理权限。实验室与设备档案通过管理员“实验室”入口维护。

登录页选择“教师与管理员”入口。前端不选择或提交身份，教师或管理员角色由数据库确定。教师登录后进入教师入口，管理员可查看本人管理的实验室列表并维护授权范围内的档案；服务端对每次管理查询重新检查数据库中的角色与管理关系。学生和教师直接请求管理接口也会被拒绝。

教师、管理员和学生共用本地会话、刷新恢复与退出接口。同一浏览器会话只保留当前身份，切换为本地登录会清理等待中的校园短信验证。教师和管理员登录不依赖校园认证适配服务的可用性。

## 跨实验室资源查询

PB-04 在登录后的页面展示场地和设备列表。选择实验室、输入资源名称后点击“查询”，两个条件同时生效；“重置”恢复全部资源。名称采用不区分大小写的部分匹配，`%`、`_` 等字符按原文匹配。无结果、服务失败和加载状态分别显示。

列表显示资源名称及编号、所属实验室、地点、用途和运行状态。设备地点取自所属实验室；尚未填写的地点或用途显示“未填写”。实验室和设备分别保存 `active`、`disabled` 状态，页面对应“正常”“已关闭”或“已停用”；正常设备位于已关闭实验室时，另显示“所属实验室已关闭”。点击资源名称可查看使用条件与当日时段。

师生可查询所有实验室，包括关闭或停用资源；管理员也可只读查询全部资源，管理操作仍受所属实验室限制。查询接口见 [接口说明](docs/api.md)。

可选演示数据包括三个实验室、两台分属不同实验室的同名示波器、一台停用显微镜，以及关闭实验室内的正常设备。加载 `.env` 后，在 `EXP` 中执行：

```bash
psql "$LAB_DATABASE_URL" -v ON_ERROR_STOP=1 -f database/seed.sql
```

演示记录使用 `DEMO-` 编号，重复执行不覆盖已有同编号资源资料，不创建账号或授予管理权限。演示开放安排为导入当天起 15 天的 09:00—17:00，重复导入不增加相同开放记录。实际档案及验收入库维护见“实验室与设备档案”。

## 资源详情与时段选择

PB-04 从查询列表进入场地或设备详情，展示地点、用途、实验室准入要求及设备资格要求。选择日期后点击“查看时段 / 刷新”，按北京时间显示当天 48 个半小时时段，末格结束时间为 24:00。

时段区分空闲、占用、未开放和停用。设备时段须同时落在设备及所属实验室的开放安排内，没有开放记录时显示未开放。关闭实验室使整室与室内设备均不可选择；单台设备停用不影响其他正常设备，但阻止整室选择，并显示协调提示。

有效整室预约占用实验室及室内设备，单台设备预约占用该设备并阻止同一时段的整室选择。时段包含开始、不包含结束，相邻时段不冲突；取消预约不再占用。详情只返回占用状态，不返回预约人的信息。

点击一个未来空闲时段可选择 30 分钟，再点击另一格可扩展为连续区间；区间不能跨过占用、未开放、停用或已过期时段。更换日期、资源或刷新时清除选择。师生可在设备详情中提交所选区间，服务端重新校验最新状态、准入和设备资格。

基础数据由数据库提供：`laboratories.access_requirement` 保存准入说明，`equipment.qualification_requirement` 保存设备或类别资格说明；空白设备资格说明表示无额外要求。`laboratory_openings` 和 `equipment_openings` 按日期记录开放区间，起止分钟均为 30 的倍数，例如 09:00—17:00 为 540—1020。开放安排维护界面在 PB-03 实现。

`reservations` 保存整室或设备的日期、起止分钟、负责人关联和 `confirmed`／`cancelled` 状态。资源目标和负责人关联各选一种：`laboratory_id`／`equipment_id`，以及 `student_id`／`local_account_id`。详情读取其中的有效占用；设备预约由 PB-05 写入，整室预约入口在 PB-05 实现。

## 设备预约

PB-05 允许学生和教师在设备详情中选择时段并点击“提交设备预约”。条件满足后自动确认，显示预约编号并刷新占用；管理员使用只读查询入口。预约负责人取自登录会话，客户端不能指定他人代约。

使用前应用最新 `schema.sql`。实验室准入记录位于 `laboratory_admissions`，设备或类别资格位于 `equipment_qualifications`，类别档案位于 `equipment_categories`，设备通过 `category_id` 关联类别。两类授权分别检查，设备资格不能替代实验室准入；学生使用 `student_id`，教师使用 `local_account_id`，数字 ID 相同也不共享权限。

普通设备只要求实验室准入。`qualification_requirement` 有非空文字时，还要求目标设备或其类别的资格授权；撤销授权后不能新增预约。授权维护界面在 PB-03 实现，当前由项目负责人配置数据库。例如，在预建 `teacher01` 并导入演示资源后，为该教师配置基础物理实验室准入：

```sql
INSERT INTO laboratory_admissions(laboratory_id, local_account_id)
SELECT l.id, a.id FROM laboratories l CROSS JOIN local_accounts a
WHERE l.code='DEMO-LAB-A' AND a.account='teacher01' AND a.role='teacher'
ON CONFLICT DO NOTHING;
```

学生准入以 `students.campus_id` 找到本地学生记录后写入 `student_id`。单机资格写入 `equipment_qualifications.equipment_id`，类别资格写入 `category_id`，目标和人员关联均各选一种。演示数据不自动授予这些权限。

预约区间必须在未来、同一天内，以 30 分钟为单位，完整覆盖在实验室与设备的开放安排中；可以跨相邻开放记录，但不能跨未开放间隙。关闭实验室、停用设备、整室占用或同台设备占用会阻止提交，同室其他设备的单台预约不阻止当前设备。资格、开放条件或占用改变后，以提交时的事务校验为准。

数据库使用实验室行锁串行处理本室预约写入，预约触发器统一检查整室与设备冲突；相邻区间仍可成功。这一做法适合本项目的本地实验规模。网络中断时页面不自动重试，提示刷新确认状态；明确确认后保留编号，即使后续时段刷新失败也不会显示成预约失败。提交后可切换到“我的预约”查询记录，可在“我的预约”中取消尚未开始且未登记使用的本人预约。

## 本人预约与处理结果

PB-06 为学生和教师提供“我的预约”入口，显示本人整室、设备预约的资源、日期、起止时间和状态，按预约日期、开始时间及编号倒序排列。点击记录可读取本人详情；切换到此入口或点击“刷新记录”时重新查询，未有记录时显示空列表提示。预约时间届满不会自动变成使用已完成。

应用最新 `schema.sql` 后，`reservations` 增加 `cancellation_source`、`cancellation_reason` 和 `cancelled_at`。取消来源为 `user`（本人）、`administrator`（管理员）或 `system`（系统），时间使用 `TIMESTAMPTZ` 保存并按北京时间展示。已有取消记录缺少元数据时，保留空值，页面提示未记录。

已取消且来源为 `system` 的本人记录在“系统取消通知”中显示资源、预约时段、原因及取消时间，可打开关联详情。通知从同一条预约记录读取，刷新后与处理结果一致；本人或管理员取消不会被误标为系统通知。本人取消保留来源、原因和时间，故障停用与系统取消流程在 PB-10 实现。

列表和详情均按登录会话中的身份及本地 ID 限定范围，不接受客户端指定预约人。学生与教师 ID 即使相同也不共享记录。读取他人编号与不存在编号均返回 404，管理员通过后续管理接口查看授权范围内的安排，不能借用个人入口读取他人记录。

## 实验室与设备档案

PB-02 在管理员“实验室”入口提供三个栏目：实验室档案、设备台账和变更历史。使用前按“数据库”部分执行最新的 `database/schema.sql`，已有资源及关联记录会保留。

实验室档案维护名称、位置、用途和负责人；管理员关系从预建管理员账号中选择。初始实验室及首位管理员仍由预置数据建立。移除自己的管理关系后，该账号失去本实验室的后续访问权限。

设备台账可登记验收入库或编辑已有设备，填写全局唯一编号、名称、型号、购入及验收日期、负责人、用途和设备资格要求。日期采用 YYYY-MM-DD，验收不能早于购入；普通设备的额外资格要求可留空。设备归属由当前管理实验室确定，编辑保留设备 ID、预约和其他历史关联。存在尚未结束的有效预约时，拒绝直接修改资格要求。

每次保存将变更前后资料、操作人及北京时间写入档案历史，与资料更新处于同一事务；保存失败不会留下部分修改。师生在资源详情中可查看负责人、型号和购入／验收日期。保存响应不确定时，先刷新确认结果，页面不会自动重试。

## 检查与构建

在 `frontend` 中执行：

```bash
npm run typecheck
npm test
npm run format:check
npm run build
```

`npm run format` 统一前端格式；C++ 格式约定见 `backend/.clang-format`。前端构建产物位于 `frontend/dist`。`npm run preview` 仅预览静态构建，前后端联调使用 `npm run dev`。

在 `EXP` 中运行认证适配单元测试：

```bash
auth-adapter/.venv/bin/python -m unittest discover -s auth-adapter -p test_service.py -v
```

安装 PostgreSQL 命令行工具并编译后端后，可运行集成测试：

```bash
auth-adapter/.venv/bin/python backend/tests/student_auth_integration.py
```

集成测试使用临时 PostgreSQL、测试 CAS 和真实 C++ HTTP 路由，覆盖学生身份关联、短信验证、本地密码验证、角色及实验室授权、授权撤销、退出会话失效、账号预建事务回滚及数据库失败。资源测试覆盖筛选、空结果、使用条件、半小时时段、开放交集、整室与设备双向占用及边界。预约测试覆盖授权、非法区间、并发冲突、事务等待和失败不写入；个人查询另覆盖两类记录、取消来源与原因、系统通知、旧记录空值、身份与编号越权、空结果及刷新一致性。档案测试覆盖建档编辑、唯一编号、归属及日期校验、当前角色与管理关系、变更历史、已有预约保护和历史写入失败的整笔回滚。测试不请求校园服务，需要本机 8080 端口空闲，结束后关闭临时服务并清理临时数据库。

## 协作约定

前后端共同维护接口路径、请求参数、响应字段和错误状态；业务接口统一使用 `/api` 前缀。提交前完成相关构建检查，数据库密码及本地配置保存在忽略的环境文件中。新增预约功能时，重点验证使用资格与重叠时段的处理。
