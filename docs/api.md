# 身份认证、资源查询与实验室管理权限接口

浏览器与后端同源访问，响应均为 JSON 且不缓存。登录态由 HttpOnly、SameSite=Strict 的 `LAB_SESSION` Cookie 管理；前端请求携带 Cookie，不保存令牌。以下列出当前已实现接口，功能编号对应 [产品待办列表](../md/2.1-产品待办列表.md)。

| 方法与路径 | 请求 | 成功响应 |
| --- | --- | --- |
| `POST /api/auth/student/login` | `{"account":"校园账号","password":"校园密码"}` | `{"status":"authenticated","user":{"id":"本地ID","campus_id":"学号","name":"姓名","role":"student"}}` |
| 同上，校园要求短信验证 | 同上 | `{"status":"mfa_required","expires_in":300}`，此时尚未登录 |
| `POST /api/auth/student/verify` | `{"code":"短信验证码"}` | 认证成功响应同登录；验证状态绑定当前 Cookie，不接受浏览器指定的验证标识 |
| `POST /api/auth/local/login` | `{"account":"预建账号","password":"密码"}` | `{"status":"authenticated","user":{"id":"本地账号ID","account":"预建账号","name":"姓名","role":"teacher或administrator"}}` |
| `GET /api/auth/me` | 无 | `{"user":当前身份}`，学生包含 `campus_id`，本地账号包含 `account`；均包含 `id`、`name` 和 `role` |
| `POST /api/auth/logout` | `{}` | `{"status":"logged_out"}`，同时清除待完成的短信认证 |

错误响应统一为 `{"message":"可展示的错误提示"}`。

| HTTP 状态 | 含义 |
| --- | --- |
| 400 | 请求参数无效、缺少必要字段，或没有当前会话对应的短信验证流程 |
| 401 | 登录或验证码失败，或当前请求尚未登录、会话已失效 |
| 403 | 校园返回的身份不属于学生，或当前用户无管理接口、目标实验室的访问权限 |
| 404 | 场地或设备不存在，或未找到本人有权读取的预约详情 |
| 409 | 预约区间占用、资源关闭／停用、不在开放安排内、设备编号重复，或资格变更影响有效预约 |
| 410 | 短信验证已过期或已使用，需重新输入账号密码 |
| 502 | 校园身份信息不完整，无法建立本地身份 |
| 503 | 认证服务、上游接口或本地数据库暂不可用 |

认证成功不自动授予实验室准入或设备资格。学生账号以校园认证返回的学号作为唯一关联键，重复登录更新姓名和最后登录时间；不保存校园密码、短信验证码及校园令牌。本地账号通过 `database/create_local_account.py` 预建，只保存加盐密码摘要，角色取自数据库，忽略请求中的角色或管理范围。仅在本地身份写入或账号登录时间更新成功后建立会话。

`students` 与 `local_accounts` 的数字 ID 各自独立，调用者必须结合 `role` 区分身份来源，不可仅凭数字 ID 判断角色。同一会话仅保存一种身份；本地登录、学生登录、短信验证失败不保留之前的登录身份。

## 跨实验室资源查询

学生查询按会话身份校验实验室准入、设备资格和资源状态。实验室内若有停用设备，整室不出现在学生结果中，仍可返回符合条件的单台设备。教师及管理员查询包含所有运行状态。未登录返回 401，数据库查询失败返回 503。

| 方法与路径 | 参数 | 成功响应 |
| --- | --- | --- |
| `GET /api/labs` | 无 | `{"laboratories":[{"id":"1","code":"LAB-001","name":"教学实验室"}]}`，按编号排序。对学生返回至少有一项可预约资源的实验室 |
| `GET /api/resources` | 可选 `lab_id`（实验室 ID）、`name`（资源名称） | `{"resources":[资源对象]}`，无结果为 `{"resources":[]}` |

两个筛选条件同时生效。省略参数或传空字符串表示不限制；名称去除首尾空白后，按不区分大小写的字面子串匹配，`%` 和 `_` 不作通配符。`lab_id` 接受不超过 18 位的数字 ID，无对应实验室返回空数组，格式无效返回 400。结果按实验室编号、场地优先、资源编号排序，返回满足条件的全部资源。

例如，查询实验室 `1` 内名称包含“示波器”的设备：`GET /api/resources?lab_id=1&name=%E7%A4%BA%E6%B3%A2%E5%99%A8`。

```json
{
  "resources": [
    {
      "type": "equipment",
      "id": "1",
      "code": "EQ-001",
      "name": "数字示波器",
      "location": "实验楼 A 座 201",
      "purpose": "测量电信号波形",
      "status": "active",
      "laboratory": {
        "id": "1",
        "code": "LAB-001",
        "name": "教学实验室",
        "status": "active"
      }
    }
  ]
}
```

`type` 为 `laboratory`（场地）或 `equipment`（设备），资源标识由 `type` 和 `id` 共同确定。场地的 `laboratory` 指向自身；设备通过外键归属实验室，地点来自实验室，名称和用途来自设备记录。地点和用途尚未填写时返回空字符串。

`status` 表示资源自身运行状态，`active` 为正常，`disabled` 为实验室已关闭或设备已停用。`laboratory.status` 单独返回实验室状态；设备自身正常也可能受实验室关闭限制。具体开放时间和占用由详情接口提供。

## 资源详情与半小时时段

`GET /api/resources/{type}/{id}?date=YYYY-MM-DD`，要求已登录。`type` 为 `laboratory` 或 `equipment`，`id` 为不超过 18 位的数字 ID。省略或留空 `date` 使用北京时间当天；日期须为有效的 `YYYY-MM-DD`，包括正确的闰年日期。参数无效返回 400，资源不存在返回 404，未登录返回 401，数据库失败返回 503。

成功响应结构如下，`resource` 与查询列表中的单个资源结构一致：

```json
{
  "resource": { "type": "equipment", "id": "1", "code": "EQ-001", "name": "数字示波器", "location": "实验楼 A 座 201", "purpose": "测量电信号波形", "status": "active", "laboratory": { "id": "1", "code": "LAB-001", "name": "教学实验室", "status": "active" } },
  "conditions": {
    "laboratory_access": "须具备本实验室准入权限",
    "equipment_qualification": "须完成仪器培训并获得设备资格"
  },
  "date": "2030-06-01",
  "timezone": "Asia/Shanghai",
  "slots": [
    { "start_minute": 540, "end_minute": 570, "start_time": "09:00", "end_time": "09:30", "status": "free", "selectable": true, "reason": "" }
  ]
}
```

示例只列一格，实际固定返回当天 48 格，从 00:00—00:30 到 23:30—24:00。每格包含开始、不包含结束。`conditions` 表示资源要求，不表示当前用户已经获得对应授权；设备资格说明为空时无额外要求，场地详情则提示实际操作者须分别满足所用设备的资格要求。

时段状态按以下优先顺序计算：

| `status` | 含义与条件 |
| --- | --- |
| `disabled` | 实验室关闭、目标设备停用，或整室查询时室内存在停用设备；`reason` 返回具体原因 |
| `not_open` | 未完整落入实验室开放区间；设备还必须完整落入自身开放区间，没有安排即未开放 |
| `occupied` | 与本人的任一 `confirmed` 预约重叠，或与资源占用冲突。整室查询检查本室及所有室内设备，设备查询检查本设备及所属整室 |
| `free` | 运行、开放及占用检查均通过 |

`selectable` 仅在 `status=free` 且时段开始时间晚于查询时刻时为 `true`。过去日期可查询，但不可选择。所有时间判断采用 `Asia/Shanghai`。相邻预约不冲突，`cancelled` 记录不占用。改约时可附加 `reschedule_id`，查询会略过同一资源上本人尚未开始且未登记使用的该条有效预约。

响应是查询时的状态，不包含预约人或其凭据。前端只允许连续选择 `selectable=true` 的时段，更换日期或刷新后清除选择。该接口不创建预约，写入接口会重新校验权限、开放与占用。

## 提交设备预约

`POST /api/reservations/equipment`，仅已登录的学生和教师可用，管理员返回 403。请求示例：

```json
{"equipment_id":"1","date":"2030-06-01","start_minute":540,"end_minute":600}
```

`equipment_id` 为字符串数字 ID，`date` 为有效且非空的 `YYYY-MM-DD`，起止分钟须为整数，满足 `0 <= start_minute < end_minute <= 1440` 且均为 30 的倍数。单次只使用一个日期，不支持跨天；开始时刻必须晚于服务端当前北京时间。格式或时间范围无效返回 400，设备不存在返回 404。

服务端从会话读取预约人，再核对数据库中的身份。请求中的角色、预约人 ID、状态或授权声明均不参与授权或写入。实验室准入必须存在；设备有额外资格要求时，还须具备该设备或其当前类别的资格。学生与教师适用同一规则，缺少或撤销授权返回 403。

完整区间内的每个半小时均须满足实验室及设备开放安排，设备和所属实验室须正常运行。所属整室、同台设备或本人的任一有效预约与区间重叠时拒绝。关闭／停用、未开放或冲突返回 409，数据库失败返回 503。

成功返回 **201**：

```json
{
  "message":"预约已确认。",
  "reservation": {
    "id":"42",
    "equipment_id":"1",
    "date":"2030-06-01",
    "start_minute":540,
    "end_minute":600,
    "status":"confirmed"
  }
}
```

条件检查和插入由 `book_equipment` 在一次数据库事务内完成，持有实验室与设备行锁及必要授权行锁。`reservation_overlap_guard` 对整室和设备的有效预约写入统一检查冲突。并发争抢同一时段时仅一项确认；后到请求在等待锁后读取已提交的占用。实现采用 PostgreSQL 默认 `READ COMMITTED` 隔离级别及 `VOLATILE` 函数，后者在内部查询开始时取得新快照，见 [PostgreSQL 函数可变性说明](https://www.postgresql.org/docs/current/xfunc-volatility.html)。

页面收到确认后保留编号，清除选择并重新读取时段；明确失败后也刷新状态。提交网络异常时不自动重试，提示用户先确认占用，避免在结果未知时再次提交。整室提交使用下述 laboratory 接口，与设备预约共享冲突规则。

## 本人预约与处理结果

| 方法与路径 | 成功响应 | 权限 |
| --- | --- | --- |
| `GET /api/reservations/me` | `{"timezone":"Asia/Shanghai","reservations":[],"notifications":[]}` | 仅学生或教师，返回本人的预约以及系统或管理员发起的取消通知 |
| `GET /api/reservations/{id}` | `{"timezone":"Asia/Shanghai","reservation":预约对象}` | 仅可读取本人记录，格式无效的 ID 返回 400，他人或不存在记录统一返回 404 |

两个接口未登录返回 401，管理员返回 403，数据库查询失败返回 503。预约人由会话中的 `role` 和 `id` 决定；客户端传入的人员、角色查询参数不改变范围。列表按预约日期、开始分钟及编号倒序排列，无记录返回两个空数组。详情 ID 接受不超过 18 位的数字字符串。

预约对象示例：

```json
{
  "id":"42",
  "date":"2030-06-01",
  "start_minute":540,
  "end_minute":600,
  "start_time":"09:00",
  "end_time":"10:00",
  "status":"cancelled",
  "resource":{
    "type":"laboratory","id":"1","code":"LAB-001","name":"教学实验室",
    "location":"实验楼 A 座 201",
    "laboratory":{"id":"1","code":"LAB-001","name":"教学实验室"}
  },
  "cancellation":{
    "source":"system",
    "reason":"实验室临时关闭",
    "cancelled_at":"2030-05-31 10:30:00"
  }
}
```

`resource.type` 为 `laboratory`（整室）或 `equipment`（设备），设备的所属实验室另由 `resource.laboratory` 表示。`status` 为 `confirmed` 或 `cancelled`，不根据当前时间推断使用完成。已确认记录的 `cancellation` 为 `null`；已取消记录包含来源、原因和取消时间，其中来源及时间可为 `null`，原因可为空字符串，表示原记录未填写，不补造处理信息。来源 `user`、`administrator`、`system` 分别对应本人、管理员及系统取消。

列表中仅对已取消且来源为 `system` 的本人记录返回通知：

```json
{
  "reservation_id":"42",
  "resource_name":"教学实验室",
  "date":"2030-06-01",
  "start_time":"09:00",
  "end_time":"10:00",
  "reason":"实验室临时关闭",
  "cancelled_at":"2030-05-31 10:30:00"
}
```

通知与对应预约在同一次查询中生成，取消时间均按北京时间输出；未记录时为 `null`。接口不返回其他预约人的身份或通知。PB-06 提供本人取消；权限撤销和故障停用分别通过 PB-03、PB-10 生成系统取消记录。

## 到场与使用登记（PB-07，T-015）

| 方法与路径 | 请求／响应 |
| --- | --- |
| `POST /api/reservations/{id}/usage` | 负责人登记到场人员、设备操作者和实际开始时间，成功返回 201、`usage` 和 `timezone` |
| `GET /api/reservations/{id}/usage` | 负责人读取 `usage`、`timezone` 和本次预约范围内的 `resources`；尚未登记时 `usage` 为 `null` |

两个接口要求学生或教师会话，按预约负责人身份和本地 ID 限定范围。未登录返回 401，管理员访问返回 403，他人预约及不存在的预约均返回 404。

登记请求示例。

```json
{
  "confirmed":true,
  "started_at":"2030-06-01 09:05:00",
  "participants":[{"role":"teacher","id":"8"}],
  "operators":[{"equipment_id":"3","role":"teacher","id":"8"}]
}
```

`confirmed` 必须是布尔值 `true`，由使用人核对后提交，缺失或未确认返回 400。`participants` 和 `operators` 均为必填数组。负责人自动登记到场，其他到场人员须来自原预约的参与者列表。`role` 取 `student` 或 `teacher`，`id` 为对应身份的本地编号字符串。设备操作者须已到场，设备须属于本次预约范围。单台设备预约须将负责人登记为该设备的操作者；整室预约可只登记到场人员。

`started_at` 可省略，省略时取服务端当前时间。填写时使用北京时间 `YYYY-MM-DD HH:MM:SS`。登记须在预约时段内进行，实际开始时间须落在该时段内且不晚于服务端当前时间。尚未开始、已过期、已取消或已登记使用的预约返回 409；实际开始时间格式或取值无效返回 400。

登记时重新检查每名到场人员的身份和实验室准入，以及每名实际设备操作者的单台设备或类别资格。负责人资格按本人检查，参与者分别检查。实验室关闭或预约范围内有停用设备时返回 409，必要权限失效返回 403。服务端按当前数据库资料保存姓名、账号和设备资料快照，客户端提交的同名展示字段不参与身份判断。

成功响应中的 `usage` 示例。

```json
{
  "id":"10",
  "reservation_id":"42",
  "started_at":"2030-06-01 09:05:00",
  "recorded_at":"2030-06-01 09:06:00",
  "recorded_by":{"role":"student","id":"1","account":"20240001","name":"测试学生"},
  "participants":[
    {"role":"student","id":"1","account":"20240001","name":"测试学生"},
    {"role":"teacher","id":"8","account":"teacher01","name":"测试教师"}
  ],
  "operators":[
    {"equipment_id":"3","equipment_code":"EQ-003","equipment_name":"示波器","role":"teacher","id":"8","account":"teacher01","name":"测试教师"}
  ]
}
```

响应中的 `timezone` 为 `Asia/Shanghai`。每个预约只保存一条使用记录，重复或并发重复登记返回 409，原记录可通过 GET 读取。登记与取消、权限变更沿用实验室行锁，等待后按最新权限校验；数据库失败返回 503。预约状态继续表达确认或取消，使用过程由独立的 `usage_records` 记录。

应用最新 `database/schema.sql` 后，既有使用记录保留原编号、预约及实际开始时间，缺失的登记人、登记时间为 `null`，人员及操作者列表为空数组。

## 结束检查与交接（PB-08，T-017）

所有响应使用 `Cache-Control: no-store`，JSON 响应包含 `timezone: "Asia/Shanghai"`。未登录返回 401。检查项配置仅限当前数据库角色为管理员且管理对应实验室的账号；角色或管理关系撤销后立即失去权限。

| 方法与路径 | 请求／响应 |
| --- | --- |
| `GET /api/admin/labs/{id}/usage-checklist` | 返回 `checklist: {revision, items}`，未配置时版本为 0、列表为空 |
| `POST /api/admin/labs/{id}/usage-checklist` | 提交 `{revision, items}`，替换本实验室配置；成功返回 200 及新版本 |
| `GET /api/reservations/{id}/handover` | 返回 `usage`、当前 `checklist` 和已上传照片的 `attachments` 元数据 |
| `POST /api/reservations/{id}/handover/attachments` | 上传照片，成功返回 201 及 `attachment` 元数据 |
| `GET /api/usage-attachments/{id}` | 返回照片原始字节及对应图片 Content-Type |
| `POST /api/reservations/{id}/handover` | 提交结束检查，成功返回 200、`message` 和已保存的 `usage` |
| `POST /api/reservations/{id}/handover/end` | 提交 `{"ended_at":"2030-06-01 10:15:00"}`，先登记实际结束时间，稍后可提交检查 |
| `GET /api/reservations/{id}/handover/incoming` | 接收人查询自己的接续预约，返回待接收的 `incoming` 列表 |
| `POST /api/reservations/{id}/handover/incoming` | 接收人提交 `{"source_reservation_id":"42"}` 确认接收，成功后结束检查进入待验收 |
| `POST /api/reservations/{id}/handover/refresh-transfer` | 交出人提交 `{}`，按当前接续安排更新待接收记录 |

负责人按会话身份及本地 ID 读取和提交自己的记录。当前有管理权限的管理员可读取结束记录和照片，不能代替负责人上传或提交。他人记录返回 404，管理员无管理权限返回 403（照片统一返回 404）。尚未开始使用返回 409。结束提交不再要求准入、设备资格或资源正常，已开始使用即使受到撤权或停用影响也可归还。

检查项配置示例。

```json
{
  "revision":0,
  "items":[
    {"id":"running","label":"持续运行设备保持规定状态","kind":"boolean","required":true,"photo_required":true},
    {"id":"keys","label":"钥匙交接情况","kind":"text","required":false,"photo_required":false}
  ]
}
```

每个实验室最多 50 项。`id` 为 1—64 个字母、数字、下划线或连字符，不能重复；`label` 为 1—200 字符。`kind` 为 `text` 或 `boolean`，`required` 和 `photo_required` 均为布尔值。布尔回答的 `false` 是有效记录，不代表验收通过。检查项可用于持续运行设备及按需物品交接。保存和结束提交均核对版本；旧版本返回 409，应重新读取配置和填写。配置与提交按实验室行锁串行处理。

照片上传为 JSON，字段为 `name`（1—255 字符）、`content_type`（`image/png` 或 `image/jpeg`）及 `data_base64`（标准 Base64 字符串，不带 data URL 前缀）。单张最多 5 MiB，每条使用最多 20 张；服务端检查大小及文件头。原始字节保存在 PostgreSQL 的 `usage_attachments` 中，随数据库持久保存。返回的元数据包含 `id`、`name`、`content_type`、`size`、`uploaded_by`、`uploaded_at`。上传成功后保留编号；响应不确定时先读取照片列表再决定是否重试。

结束提交示例。

```json
{
  "checklist_revision":1,
  "ended_at":"2030-06-01 10:15:00",
  "equipment_condition":"持续运行，读数正常",
  "environment_restoration":"台面已清理",
  "anomalies":"无",
  "item_handover":"钥匙已归还值班台",
  "attachment_ids":["7"],
  "checks":[
    {"id":"running","value":true,"attachment_ids":["7"]},
    {"id":"keys","value":"已归还"}
  ]
}
```

`equipment_condition`、`environment_restoration`、`anomalies` 为必填非空文字，每项最多 5000 字符，无异常填写“无”；`item_handover` 可省略。`checks`、`attachment_ids` 必须为数组。配置中必填项须有对应类型的回答，文字回答不能为空；非必填项可省略，快照中的回答为 `null`。要求照片的检查项必须关联至少一张本次使用上传的照片，该编号也须包含在顶层 `attachment_ids` 中。未知或重复检查项、跨使用记录的照片、缺少必填项及格式错误均返回 400。

`ended_at` 使用北京时间 `YYYY-MM-DD HH:MM:SS`，不得早于实际开始或晚于服务端当前时间；可以跨天和超过预约结束时间，原预约时段不变。提交人和提交时间由服务端确定。

交接详情的 `next_reservation` 返回下一条有效接续预约。整室使用匹配同室预约，单台设备使用同时匹配同设备和所属整室预约。接续预约可在未来日期，须尚未结束。若该预约的负责人是本人，按自行检查处理。有接收人时，交出人提交检查时须带回 `next_reservation_id` 和 `next_starts_at`，分别对应预览的 `reservation_id` 和 `starts_at`。接收人独立确认后才进入 `pending_acceptance`。若接续预约变更，接口返回 409，交出人可刷新并更新交接对象。已保存的检查可沿用。

自行提交或接收确认成功后，`usage.status` 为 `pending_acceptance`，并保存结束时间、提交时间、提交人及检查快照。交接流程另保存 `usage.handover` 的接收预约、双方身份、交出时间和接收时间。检查快照保存配置版本、项目要求、回答、照片编号及标准检查说明。

重复提交、提交后上传照片返回 409；并发提交只有一次成功。数据库失败返回 503，结束状态、时间及快照共同回滚。结果不确定时先 GET 核对原记录，不自动重发 POST。待验收不会自动完成交接、停用资源或延长预约；管理员验收和整改由 PB-09 处理。

### 使用超时通知（T-038）

服务端约每 10 秒检查预约结束时间，为尚未登记实际结束的使用写入一次通知。`GET /api/reservations/me` 的 `overtime_notifications` 返回本人预约编号、资源名称、北京时间的 `scheduled_end` 和 `notified_at`，以及是否已经登记实际结束。超时后完成使用时，历史通知仍可查阅。

### 设备状态与结束检查总览（T-039）

`GET /api/admin/labs/{id}/equipment-checks` 返回实验室内每台设备的 `status`、`laboratory_status` 与 `checks`，检查按实际开始时间倒序排列。可组合指定 `equipment_id`、`from` 和 `to`。日期使用 `YYYY-MM-DD`，按北京时间的预约日期筛选，包含起止两天，可只指定一端。整室预约按已登记的实际操作设备列入。每项返回预约编号、负责人、预约日期、实际时间和 `progress`（`in_use`、`unsubmitted`、`waiting_for_handover`、`submitted` 或 `accepted`）。无权访问返回 403，日期或设备 ID 格式无效返回 400，设备不存在或不属于当前实验室返回 404。

## 验收与整改（PB-09，T-019）

| 方法与路径 | 请求／响应 |
| --- | --- |
| `GET /api/admin/labs/{lab}/handovers` | 返回本实验室已提交的 `handovers` 及可分派的 `assignee_options`；可用 `?status=pending_acceptance`、`rectification` 或 `completed` 筛选 |
| `GET /api/reservations/{id}/acceptance` | 负责人或所属实验室管理员读取 `review: {usage, rectifications, history}` 及 `can_review` |
| `POST /api/admin/labs/{lab}/handovers/{id}/review` | 管理员执行验收、分派或复查；成功返回 200、`message` 和更新后的 `review` |
| `GET /api/rectifications/me` | 返回当前账号被分派的整改、处理历史、预约编号、资源名称、使用状态及 `review_revision` |
| `POST /api/rectifications/{id}/result` | 责任人提交 `{revision, result}`，成功返回 200、本项 `rectification`、`usage_status` 和新 `review_revision` |

所有接口要求登录，无会话为 401；响应不缓存，包含 `timezone: "Asia/Shanghai"`。管理员权限按当前角色和实验室管理关系检查，无权限为 403。师生仅能读取本人负责的完整验收记录，他人记录为 404；被分派的责任人通过本人整改接口读取其任务，不取得其他参与者或其他整改的完整使用资料。尚未登记使用的验收详情返回 409，使用中记录不进入管理员验收列表。

`handovers` 每项包含 `usage`、`resource`、`can_review` 和 `open_rectification_count`，按提交时间及编号倒序。`assignee_options` 包含已登记学生、教师，以及管理本实验室的管理员，字段为 `role`、`id`、`account`、`name`。`can_review` 表示身份及管理权限允许处理，实际操作还须满足当前流程状态。管理员可读取自己曾负责的使用，但不能自行验收、分派或复查；即使教师账号后来转为管理员，仍按原负责人关联拒绝操作。

所有写入须提供从 `usage.review_revision` 或本人任务中取得的整数 `revision`。同一使用的任意验收或整改操作成功后，版本加 1；旧版本返回 409，应重新读取。每次写入依次锁定实验室、预约、使用及相关整改，等待后重新检查权限和版本。

正常验收通过：

```json
{"action":"accept","revision":0,"opinion":"已核对设备状况和场地恢复，验收通过"}
```

仅待验收且没有未解决整改的记录可直接通过。成功后使用状态为 `completed`，保存服务端确定的 `completed_at`、`completed_by`。已完成记录不能重复处理。

要求整改并分派责任人：

```json
{
  "action":"rectify",
  "revision":0,
  "opinion":"场地及线缆需整理后复查",
  "issues":[
    {"description":"清理台面残留物","assignee":{"role":"student","id":"1"}},
    {"description":"整理设备线缆","assignee":{"role":"teacher","id":"8"}}
  ]
}
```

待验收或整改中均可新增问题，每次 1—50 项。`description` 为 1—5000 字符的非空文字，`assignee` 使用本地身份编号字符串，角色为 `student`、`teacher` 或 `administrator`。所有责任人须存在且当前身份有效，管理员还须管理本实验室；服务端保存其姓名和账号快照。任一项无效时整批不创建。

每项整改包含 `id`、`usage_id`、`description`、`assignee`、`status`、`result`、`created_by`、`created_at`、`updated_at`、`resolved_at`。新任务为 `assigned`。仅当前被分派的账号可通过结果接口提交非空、最多 5000 字符的 `result`；提交后为 `pending_review`，交接仍处于整改中。重复提交或非待处理状态为 409，其他账号请求该任务为 404。这里的责任人独立于预约准入和设备操作资格。

管理员重新分派：

```json
{"action":"assign","revision":2,"opinion":"由值班教师继续处理","rectification_id":"5","assignee":{"role":"teacher","id":"8"}}
```

未解决的任务可重新分派，包括待复查任务。分派后回到 `assigned`，清空当前处理结果，原责任人失去提交权限；原责任和处理结果留在历史中，新责任人须重新提交。

管理员复查：

```json
{"action":"recheck","revision":4,"opinion":"残留物已清理，复查通过","rectification_id":"5","decision":"pass"}
```

`decision` 为 `pass` 或 `fail`，仅 `pending_review` 可复查。通过后该项为 `resolved`，保存复查时间；不通过回到 `assigned`，责任人可再次提交，历次结果和意见均保留。最后一项整改通过后，使用自动成为 `completed`，保存完成验收人及时间。尚有未复查通过的问题时不能完成交接。

所有管理操作的 `opinion` 均为 1—5000 字符的非空文字。`rectification_id` 必须属于路径对应的使用，跨记录或不存在的编号返回 404。无效格式为 400，流程状态或版本冲突为 409，数据库失败为 503。`history` 按编号顺序返回 `id`、`rectification_id`、`action`、`actor`、`details`、`recorded_at`，动作包含 `accept`、`rectify`、`assign`、`result`、`recheck_pass`、`recheck_fail`；服务端保存操作人、版本、意见、责任人及当次处理结果，时间按北京时间输出。

使用状态、整改任务及历史在同一事务提交或回滚。待验收、整改、验收通过均不改变资源运行状态、预约时段或结束检查快照；停用与维修恢复分别由 PB-10、PB-11 处理。响应不确定时先读取原记录，客户端不自动重试写入。

## 故障核实与停用（PB-10，T-021）

| 方法与路径 | 请求／响应 |
| --- | --- |
| `POST /api/faults` | 上报故障，成功返回 201、`fault`、`timezone` |
| `GET /api/faults/me?status=` | 本人上报列表，返回 `faults`；管理员仅返回当前管理范围内本人上报的记录 |
| `GET /api/faults/{id}` | 上报人或当前所属管理员读取详情，返回 `fault` |
| `POST /api/faults/{id}/attachments` | 上报人补充照片，成功返回 201 和更新后的 `fault` |
| `GET /api/fault-attachments/{id}` | 上报人或当前所属管理员下载原始 PNG／JPEG，返回对应 MIME 类型及 `X-Content-Type-Options: nosniff` |
| `GET /api/admin/labs/{lab}/faults?status=` | 当前实验室的故障列表，返回 `faults` |
| `GET /api/admin/labs/{lab}/faults/{id}/impact` | 停用预览，返回 `revision`、`resource_status`、`impact` |
| `POST /api/admin/labs/{lab}/faults/{id}/verify` | 核实不成立或确认停用，返回更新后的 `fault` |
| `POST /api/admin/labs/{lab}/faults/{id}/handling` | 记录已登记使用的线下处置，返回更新后的 `fault` |

所有接口要求登录，所有响应均不缓存，JSON 响应含 `timezone: "Asia/Shanghai"`。列表 `status` 留空时返回全部状态，可选 `reported`（待核实）、`dismissed`（核实不成立）、`confirmed`（故障已确认）、`processing`（处理中）、`pending_review`（待复查）、`resolved`（已解决）或 `archived`（已归档）。编号均为字符串，版本为整数。详情包含 `id`、`laboratory_id`、`resource`、`reservation_id`、`description`、`reporter`、`status`、`revision`、`reported_at`、`verified_by`、`verified_at`、`verification_opinion`、`attachments`、`impacts`、`history`；时间按北京时间输出，尚未核实的核实字段为 `null`。

### 上报及照片

```json
{
  "resource_type":"equipment",
  "resource_id":"12",
  "reservation_id":"31",
  "description":"运行时出现异常振动，请核实。"
}
```

`resource_type` 为 `equipment` 或 `laboratory`，描述须为 1—5000 字符。师生须关联本人的预约，且已登记使用、状态为使用中、待验收或整改中。整室预约可上报本室或室内设备；单台设备预约可上报该设备或所属实验室。管理员仅可在当前管理范围上报，`reservation_id` 可省略；指定时须与目标资源关联。服务端读取当前身份和姓名，忽略请求中的上报人、核实人及时间。

上报后为 `reported`，资源仍正常可用。照片可选，仅上报人可在核实前补充：

```json
{"name":"故障照片.png","content_type":"image/png","data_base64":"PNG原始字节的Base64"}
```

限制为 PNG／JPEG、单张不超过 5 MiB、每条故障最多 20 张；格式、签名、大小及所属关系由服务端校验。照片保存到 PostgreSQL，详情仅返回编号、名称、类型、大小及上传时间。每次补充照片递增版本，管理员须重新读取后核实。

### 核实不成立

```json
{"revision":0,"decision":"dismiss","opinion":"核实为正常运转声音，不构成故障。"}
```

核实意见为 1—5000 字符。成功后状态为 `dismissed`，保存核实人、时间和意见，不改变资源、预约或使用记录；已核实记录不能重复处理。

### 预览并确认停用

预览响应示例：

```json
{
  "revision":0,
  "resource_status":"active",
  "impact":{
    "cancel_reservation_ids":["41","42"],
    "retain_reservation_ids":["31"],
    "reservations":[
      {"id":"31","date":"2030-06-01","start_minute":540,"end_minute":600,
       "resource_name":"数字示波器","effect":"retain","usage_id":"9","usage_status":"in_progress",
       "owner":{"role":"student","id":"1","name":"学生姓名","account":"学号"}}
    ]
  },
  "timezone":"Asia/Shanghai"
}
```

`reservations` 包含全部受影响记录，示例省略两条待取消记录；`effect` 为 `cancel` 或 `retain`。未登记使用的预约中 `usage_id` 和 `usage_status` 为 `null`。两组编号按数字 ID 升序返回，确认时原样提交：

```json
{
  "revision":0,
  "decision":"disable",
  "opinion":"核实设备故障，停用并联系负责人。",
  "resource_status":"active",
  "cancel_reservation_ids":["41","42"],
  "retain_reservation_ids":["31"]
}
```

服务端在实验室锁内重新检查当前权限、故障版本、资源状态及影响清单。未提供确认清单返回 400，状态、版本或清单变化返回 409，须重新预览并由用户确认。不自动重试。补充照片、新增或取消预约、登记实际使用均可能使原预览过期。

单台设备停用只把该设备设为 `disabled`，影响对应设备和本室整室预约；关闭实验室只把实验室设为 `disabled`，影响整室及所有室内设备预约。两种操作都阻止受影响资源的新预约和开始登记，其他设备自身状态不被改写。

尚未登记实际使用、且预约结束时间仍在未来的受影响记录会被取消；这也包括已到预约开始时间但尚未登记的记录。取消记录保存 `cancellation_source: "system"`、含故障编号和核实意见的原因、统一的取消时间，并通过原有本人预约接口生成站内通知。已取消或已过期且未使用的预约不被覆盖。

预约尚未结束且已有使用记录时，预览会保留该预约。超出预约时段但仍为 `in_progress` 的使用也会保留并标记受影响。故障详情的 `impacts` 返回 `reservation_id`、`usage_id`、`effect`（`cancelled`／`retained`）、`handling_note`、`handled_by`、`handled_at`。使用详情通过 `fault_impacts` 返回 `fault_id`、`effect` 及处置字段。已开始的负责人可继续提交结束检查。

### 已开始使用的处置

```json
{"revision":1,"reservation_id":"31","note":"已联系负责人，停止操作并现场断电。"}
```

仅已确认故障中的 `retained` 预约可记录处置。`note` 须为 1—5000 字符，成功后递增故障版本，保存最新情况、当前管理员及时间；历次说明留在 `history`，不把处置记录当作结束交接、验收或维修恢复。

### 权限、历史及事务

故障详情和照片只供上报人或当前所属管理员读取；普通用户读取他人详情或照片返回 404，管理员越过当前管理范围返回 403（照片统一返回 404）。上报人的影响明细仅包含其本人的预约，不返回其他使用人的编号、身份或处置说明。管理员的影响预览包含联系负责人所需的姓名和账号，按管理范围限制。

`history` 按编号顺序返回 `id`、`action`、`reservation_id`、`actor`、`details`、`recorded_at`。动作包括 `report`、`attachment`、`dismiss`、`disable`、`handling`。停用事件保留意见、原资源状态及取消／保留编号；普通用户的历史会隐藏他人预约编号和处置记录。

停用、取消、影响标记与历史写入在同一事务提交。失败返回 503，全部回滚，通知直接读取已取消的预约。预约、开始使用与停用按实验室串行处理，并发新增预约或登记可能使原影响清单过期。参数错误返回 400，流程状态或版本冲突返回 409。响应不确定时先 GET 原记录核对。

## 维修复查与恢复（PB-11，T-023）

| 方法与路径 | 请求 |
| --- | --- |
| `POST /api/admin/labs/{lab}/faults/{id}/start` | `{"revision":1}`，将已确认的故障标为处理中 |
| `POST /api/admin/labs/{lab}/faults/{id}/repair` | `{"revision":1,"responsible_person":"王工","result":"已更换损坏部件并完成测试。"}` |
| `POST /api/admin/labs/{lab}/faults/{id}/repair-review` | `{"revision":2,"decision":"pass","opinion":"功能和安全检查均通过。"}` |
| `POST /api/admin/labs/{lab}/faults/{id}/archive` | `{"revision":3}`，归档已解决或核实不成立的故障 |

以上操作均须提交最新的 `revision`，仅限有该实验室管理权限的管理员，成功返回 200、更新后的 `fault` 和 `timezone`。维修责任人填写实际处理人的姓名，可记录线下维修人员。系统从会话记录登记人和复查人。责任人为 1—200 字符，结果和意见为 1—5000 字符。参数错误返回 400，未登录返回 401，无管理权限返回 403，故障缺失或不属于路径实验室返回 404，故障或维修状态不符、资源未停用或版本过期返回 409。

资源停用后，可在已确认或处理中登记维修结果，故障和维修状态均变为 `pending_review`。管理员复查可提交 `pass` 或 `fail`。不通过时 `repair.status` 为 `rejected`，故障退回 `processing`，资源继续停用，重新登记结果后可再次复查。通过时 `repair.status` 为 `passed`，故障进入 `resolved`。同一资源的已确认故障全部通过后，服务端恢复该资源的自身状态。设备恢复后，所属实验室若仍关闭，设备依然不可预约。实验室恢复后，仍停用的设备继续禁止单台预约，并阻止整室预约。已取消预约继续显示取消状态和原通知。

现有故障详情和列表包含 `repair`，尚未登记维修时为 `null`。该对象返回 `responsible_person`、`result`、`status`、`recorded_by`、`recorded_at`、`reviewed_by`、`reviewed_at` 和 `review_opinion`。历次登记和复查保存在 `history`，动作分别为 `repair` 和 `repair_review`。复查事件的 `details.resource_restored` 标记本次操作是否恢复了目标资源。开始处理和手动归档分别记录 `start` 和 `archive` 事件，`details.previous_fault_status` 保存操作前的状态。归档后仅可读取，重复发生的故障须重新上报。资源当前状态见 `resource.status` 和 `resource.laboratory_status`。

维修结果、故障版本、资源状态与历史在同一事务处理，并与停用及预约共用实验室锁。失败时返回 503，事务回滚。响应不确定时先读取故障详情。

## 运行历史（PB-12，T-025）

`GET /api/admin/labs/{id}/history` 返回指定实验室的运行历史。仅当前管理该实验室的管理员可查询，每次请求检查管理关系。

| 可选参数 | 含义 |
| --- | --- |
| `equipment_id` | 本实验室的设备 ID。省略时查询整间实验室及所有设备。指定时返回该设备记录和实验室级记录，包括整室预约。 |
| `from`、`to` | `YYYY-MM-DD`，按北京时间筛选事件发生日期，包含起止日期，可单独指定任一端。 |
| `offset` | 从 `0` 起的记录偏移量，默认 `0`。用上次响应的 `next_offset` 读取下一页。 |

成功响应包含 `events`、`timezone`（`Asia/Shanghai`）和 `next_offset`。每页最多 50 条，按事件时间倒序排列，同一时刻按记录类型和编号固定排序。最后一页的 `next_offset` 为 `null`。

每条事件包含唯一 `id`、`kind`、`action`、北京时间 `occurred_at`、`resource`（`type`、`id`、`code`、`name`）、`actor` 和 `details`。`reservation_id`、`usage_id`、`rectification_id` 和 `fault_id` 标识已关联的记录，缺失时为 `null`。没有保存操作人的历史记录会返回 `actor: null`。

| `kind` | 记录内容 |
| --- | --- |
| `archive` | 档案变更前后的资料。 |
| `reservation` | 预约时段和取消。`scheduled` 的时间为预约时段开始时间，`cancelled` 的时间为实际取消时间。 |
| `usage`、`handover` | 实际开始使用和提交结束交接，保留登记时间、人员和检查结果。 |
| `acceptance`、`rectification` | 使用验收及整改分派、处理与复查，保留意见、责任人和处理结果。整改复查通过时用 `details.handover_completed` 标记这次复查是否完成整项交接。 |
| `fault`、`repair` | 故障上报、核实、现场处置、维修及恢复复查。 |

查询参数无效返回 400，未登录返回 401，无该实验室管理权限返回 403，设备不存在或不属于路径实验室返回 404。

## 交接、故障与实验室关闭联动（T-027）

在项目目录加载 `.env` 并执行 `python3 database/seed_verification.py`。本批次的登录账号、实验室、预约与故障编号见 `.verification` 下生成的清单。以下路径中的 `{lab}` 为实验室 ID，`{fault}` 为故障 ID，`{reservation}` 为预约 ID。

| 场景 | 角色及请求 | 核对结果 |
| --- | --- | --- |
| B 室示波器待核实 | 管理员 `GET /api/admin/labs/{lab}/faults/{fault}/impact`，核对清单后 `POST /api/admin/labs/{lab}/faults/{fault}/verify` | 上报时设备仍可预约。确认停用后，清单中的未开始预约取消，故障详情记录受影响编号。 |
| C 室已关闭 | 教师 `GET /api/reservations/me`，管理员 `GET /api/faults/{fault}` | 两项预约分别为整室和设备预约，均因故障系统取消。通知给出原因和时间，故障详情的 `impacts` 可按 `reservation_id` 对照。`resource.status` 与 `resource.laboratory_status` 均表示 C 室当前状态。 |
| C 室保留的使用 | 教师 `GET` 后 `POST /api/reservations/{reservation}/handover` | `usage.fault_impacts` 包含故障编号和现场处置。教师按 `checklist.revision` 提交实际结束时间及检查结果，`usage.status` 变为 `pending_acceptance`。 |
| C 室验收 | 管理员 `GET /api/reservations/{reservation}/acceptance`，按 `usage.review_revision` 执行 `POST /api/admin/labs/{lab}/handovers/{reservation}/review`，`action` 为 `accept` | `usage.status` 变为 `completed`。管理员可在 `GET /api/admin/labs/{lab}/history` 按预约编号核对使用、提交与验收，并按故障编号核对关闭和处置。 |
| C 室恢复 | 管理员读取故障详情并分别按最新 `fault.revision` 调用 `POST /api/admin/labs/{lab}/faults/{fault}/repair` 和 `POST /api/admin/labs/{lab}/faults/{fault}/repair-review` | 唯一的已确认故障复查通过后，`history` 的 `repair_review` 事件标记 `details.resource_restored: true`。资源重新可预约，已取消的预约保留取消状态。 |

故障与验收各用自己的版本号。停用确认遇到 409 时，重新读取故障详情和停用预览。验收遇到 409 时，重新读取该使用的验收详情。

## 管理员实验室范围

| 方法与路径 | 成功响应 | 权限 |
| --- | --- | --- |
| `GET /api/admin/labs` | `{"laboratories":[{"id":"1","code":"LAB-001","name":"教学实验室"}]}` | 平台管理员可读取全部实验室，实验室管理员可读取已获分配的实验室 |
| `GET /api/admin/labs/{id}` | `{"laboratory":{"id":"1","code":"LAB-001","name":"教学实验室"}}` | 每次请求校验平台权限或管理关系；无权限返回 403，非数字 ID 返回 400 |

未登录请求返回 401，学生和教师请求返回 403。查询不接受客户端提供的角色或实验室授权列表；移除数据库中的管理关系后，该会话对对应实验室的下一次读取即被拒绝。本接口提供管理范围的编号和名称；完整档案通过以下档案接口维护。

## 本机认证适配

Python 适配服务内部提供 `/login`、`/verify`、`/cancel` 三个 POST 接口，仅监听 `127.0.0.1:8081`，要求 `Authorization: Bearer <LAB_AUTH_SECRET>`。C++ 后端保管内部验证标识，不向浏览器返回。适配服务没有用户档案或持久会话，短信等待最多 5 分钟。

ZZU.Py 依赖固定在 `requirements.txt` 指定的提交，认证调用按该版本的 `CASClient.mfa.is_required()`、`send_sms()`、`verify_sms()`、`login()` 和 `get_user_info()` 接口完成。来源：[上游认证实现](https://github.com/Illustar0/ZZU.Py/blob/a9bd49a0b25879e87ce7eaf883559d434fef6a81/zzupy/app/auth.py)。

## 实验室与设备档案（PB-02）

所有档案请求要求管理员会话。每次请求在数据库中重新检查角色与目标实验室管理关系；未登录为 401，非管理员或无管理关系为 403，实验室 ID 格式无效为 400。资料更新和历史写入共同提交或回滚。

| 方法与路径 | 请求／响应 |
| --- | --- |
| `GET /api/admin/labs/{id}/archives` | 返回 `laboratory`、`equipment`、`managers`、`administrator_options`、`history` 和 `can_assign_managers` |
| `POST /api/admin/labs/{id}/archives/laboratory` | 保存实验室 `name`、`location`、`purpose`、`responsible_person`，均为必填文字 |
| `POST /api/admin/labs/{id}/archives/equipment` | 登记或编辑设备，字段见下例；提供 `id` 时编辑，不提供或空字符串时新增 |
| `POST /api/admin/labs/{id}/archives/managers` | 平台管理员提交 `{"ids":["实验室管理员账号的本地ID"]}` 更新授权；空数组清除分配 |

设备请求示例：

```json
{
  "code":"PHY-2026-002",
  "name":"光学测量仪",
  "model":"OPT-200",
  "purchased_on":"2026-10-10",
  "accepted_on":"2026-10-12",
  "responsible_person":"设备负责人",
  "purpose":"光学测量教学",
  "qualification_requirement":"须完成仪器培训"
}
```

除 `id` 外字段均须提供，`qualification_requirement` 可为空字符串。日期须为有效的 YYYY-MM-DD，验收不早于购入。`code` 全局唯一；设备归属由路径中的实验室确定，客户端不能通过 `laboratory_id` 调拨设备，也不能通过状态字段停用资源。

保存成功返回 `200 {"message":"档案已保存。"}`。无效资料返回 400，编辑其他实验室或不存在的设备返回 404，重复编号返回 409；设备有尚未结束的有效整室或单台预约时，修改资格要求返回 409。数据库失败返回 503，资料及历史均不提交。撤销授权后，该账号的下一次请求立即按新关系校验。

`history` 按编号倒序返回，每项包含 `id`、`action`（`laboratory`／`equipment`／`managers`）、`before_data`、`after_data`、`actor_name` 和 `recorded_at`。档案快照保留当次完整资料，新增设备的 `before_data` 为 `null`；管理员关系快照为账号 ID 数组。时间格式为 YYYY-MM-DD HH:MM:SS，按北京时间输出。

资源详情接口的 `resource` 另包含 `responsible_person`、`model`、`purchased_on` 和 `accepted_on`。旧档案未填字段显示空值或空字符串；实验室的设备专用字段为空。设备编辑保留原 ID 及预约关联，历史由 `resource_archive_history` 保存。

### Excel 批量入库（T-031）

`POST /api/admin/labs/{id}/archives/equipment-import` 接受 `{commit, rows}`。`rows` 包含 1—500 条设备记录，字段与单台入库相同，设备归属由路径中的实验室确定。

`commit: false` 返回 200、`count` 和 `issues`。每条例外含 `index`（从 0 开始的请求行索引）及 `message`。检查必填项、购入和验收日期、文件内重复编号与数据库中已有编号。`commit: true` 会重新校验权限和整批数据，成功返回 201、`count` 和 `message`。存在校验错误或编号被并发占用时返回 409，设备和档案历史在同一事务提交。

## 开放安排与使用权限（PB-03）

接口与档案管理共用管理员会话，每次在数据库重新检查角色及管理关系。未登录为 401，无权限为 403，资源不属于当前实验室为 404；参数无效为 400，冲突或影响有效预约为 409，数据库失败为 503。响应不缓存，保存不自动重试。

| 方法与路径 | 请求／响应 |
| --- | --- |
| `GET /api/admin/labs/{id}/conditions` | 返回 `access_requirement`、`equipment`、`categories`、`people`、`openings`、`permissions` |
| `POST /api/admin/labs/{id}/conditions/opening` | `{"equipment_id":"","date":"2030-06-01","windows":[{"start_minute":540,"end_minute":1020}]}`；设备 ID 为空时维护实验室，否则维护该设备 |
| `POST /api/admin/labs/{id}/conditions/permission` | `{"person":{"role":"student","id":"1"},"type":"admission","grant":true}`；`grant:false` 撤销，人员角色仅可为学生或教师 |
| 同上，单台资格 | `{"person":{"role":"teacher","id":"1"},"type":"qualification","equipment_id":"5","grant":true}` |
| 同上，类别资格 | 提交 `category_id`，服务器将在管理员可管理的相关实验室批量登记或撤销该类别资格 |
| `POST /api/admin/labs/{id}/conditions/category` | `{"equipment_id":"5","code":"SCOPE","name":"示波器"}` 新建类别并归类；或 `{"equipment_id":"5","category_id":"2"}` 归入已有类别 |
| `POST /api/admin/labs/{id}/conditions/requirement` | `{"access_requirement":"完成安全培训并取得准入"}`，更新实验室准入说明 |
| `POST /api/admin/labs/{id}/conditions/student` | `{"campus_id":"000042","name":"学生姓名"}`，添加或认领学号记录并授予当前实验室准入；已有学号保留当前姓名及登录信息 |

`openings` 每项包含 `resource_type`、`resource_id`、`opening_date`、`start_minute` 和 `end_minute`。保存替换目标资源当天的全部区间，`windows:[]` 清空当天安排。日期采用有效 YYYY-MM-DD，区间满足 `0 ≤ start < end ≤ 1440`，起止均为 30 的倍数。设备开放须被实验室开放覆盖，现有有效预约的区间仍须完整开放；失败整笔回滚。

移除实验室开放时段前，向同一接口提交拟保存的 `date` 和 `windows`，并传入 `preview:true`。响应的 `confirmation` 包含移除区间和受影响设备的移除、保留区间；若未减少开放时间则返回 `null`。提交时带回完整 `confirmation` 对象，省略 `preview`。若安排已变、确认缺失或影响有效预约，返回 409 并保留原安排。确认通过后，实验室与设备时段在同一事务中更新。

`people` 仅包含已登记学生和教师的 `id`、`role`、`account`、`name`。学生与教师 ID 各自独立。`permissions` 每项包含 `type`、`role`、`person_id`、`equipment_id`、`category_id`，准入记录的设备／类别字段为空；资格只关联单台设备或类别。资格不能替代实验室准入，负责人权限不转授参与者。

类别资格按类别和实验室保存。查询返回 `category_scopes`，列出相关受管实验室及 `device_count`，`permissions` 每项带有 `laboratory_id`。授予覆盖管理范围内当前有同类设备的实验室，撤销只移除管理范围内的对应资格。两类操作均保留其他实验室的授权。学生搜索、预约和开始使用均按设备所属实验室检查类别资格。类别编号唯一，设备有尚未结束的有效整室或单台预约时不能改类；准入说明变更同样保护有效预约。

所有成功保存返回：

```json
{"message":"使用条件已保存。","cancelled_reservation_ids":["42"]}
```

没有取消预约时列表为空。重复授予或撤销可成功。撤销会核对受影响的未开始且未登记使用的预约；满足其他有效资格的保留，其余写入 `status=cancelled`、`cancellation_source=system`、原因及北京时间，并释放占用。本人预约接口据同一记录显示系统取消通知；已开始或已登记使用的记录保留。整室参与者在 `reservations.participants` 中按 `{"role":"student或teacher","id":"人员ID"}` 登记，撤销其准入时同样核对整室预约。

开放、权限及类别修改使用与预约一致的实验室锁；跨实验室类别操作按实验室 ID 顺序锁定相关范围。权限变化与取消一并提交，等待中的新预约重新检查已提交的当前条件。

## 提交整室预约（PB-05）

`POST /api/reservations/laboratory` 仅供学生和教师登录后调用，负责人由会话决定。未登录为 401，管理员为 403。请求示例：

```json
{
  "laboratory_id":"1",
  "date":"2030-06-01",
  "start_minute":540,
  "end_minute":600,
  "purpose":"基础物理集体实验",
  "participants":[{"role":"student","account":"2026001"}]
}
```

实验室 ID 为不超过 18 位的数字字符串；日期有效，区间在未来、同一天内，起止分钟为 30 的倍数且 `0 ≤ start < end ≤ 1440`。用途为非空文字，参与者列表必须提供，可用空数组表示仅负责人使用。格式错误返回 400，不存在的实验室返回 404。

参与者角色仅为 `student` 或 `teacher`，`account` 分别表示校园学号或教师预建账号。服务器解析身份并检查当前准入，参与者未登记、账号与所选身份不符或缺少准入时返回 403。负责人同样须有准入；重复人员合并，列表中重复填写的负责人省略。请求里的其他身份字段不改变负责人或参与者身份。

实验室及室内全部设备须正常运行，区间完整落在实验室开放安排内；任一设备的开放时间不额外限制整室时段。参与者的实验室准入不授予设备操作资格，实际操作者仍须分别满足设备资格要求。实验室关闭、存在停用设备、未开放或重叠占用返回 409。

成功返回 201：

```json
{
  "message":"整室预约已确认。",
  "reservation":{
    "id":"42","laboratory_id":"1","date":"2030-06-01",
    "start_minute":540,"end_minute":600,"status":"confirmed",
    "purpose":"基础物理集体实验",
    "participants":[{"role":"student","id":"8","account":"2026001","name":"参与学生"}]
  }
}
```

`purpose` 去除首尾空白，人员列表保存提交时由数据库核实的角色、ID、账号和姓名。本人预约列表与详情也返回 `purpose`、`participants`；旧记录分别为空字符串和空数组。参与者不会因此取得负责人的个人预约查询或取消权限，公共时段接口不返回人员信息。

`book_laboratory` 在单次事务中锁定目标实验室，校验身份、准入、运行状态及开放时间，再由共享占用触发器检查整室与设备双向冲突。与整室或任意室内设备的重叠并发申请仅一项成功，相邻时段不冲突。数据库失败返回 503，不产生部分预约；网络结果不确定时先刷新本人预约和时段，不自动重试。整室取消沿用 `/api/reservations/{id}/cancel`，保留记录并释放整室及全部设备占用。

### 班级参与者预览（T-030）

`POST /api/reservations/laboratory/{id}/participants/preview` 接受 `{"accounts":["001234","001235"]}`。仅当前有该实验室准入的学生或教师可调用，每批接受 1—500 个确切学号。

响应 `students` 按首次出现顺序返回去重后的 `account`、重复次数 `duplicates`、`name` 和 `status`。状态为 `admitted`（可加入）、`not_admitted`（缺少准入）、`unmatched`（未匹配）或 `owner`（当前负责人）。姓名只在匹配且具备准入时返回。预览后将可加入学生按 `{role: "student", account}` 传入整室预约。提交时再次核对每位参与者的当前准入。

## 管理员预约安排（PB-06）

`GET /api/admin/labs/{id}/reservations` 返回目标实验室的整室和设备预约。仅管理员可调用，数据库在每次查询中重新核对当前角色与管理关系。

| 参数 | 含义 |
| --- | --- |
| `from`、`to` | 可选的 YYYY-MM-DD 日期，按北京时间的预约日期筛选，包含起止两天，可只指定一端 |
| `date` | 原有单日筛选参数，可与其他条件取交集 |
| `equipment_id` | 可选、不超过 18 位的数字字符串，筛选该设备及相关整室预约 |
| `status` | 可选，`confirmed` 或 `cancelled`，空值或省略表示全部状态 |

例如 `GET /api/admin/labs/1/reservations?from=2030-06-01&to=2030-06-03&equipment_id=5&status=confirmed`。条件同时生效。设备须属于目标实验室；不存在或属于其他实验室的设备筛选返回空列表，包含整室预约的规则不会扩大实验室访问范围。

成功返回 `200 {"timezone":"Asia/Shanghai","reservations":[预约对象]}`，无匹配记录为同结构空数组。按日期、开始分钟及编号倒序排列。预约对象与本人查询相同，另有 `owner`：

```json
{"id":"8","role":"student","account":"2026001","name":"学生姓名"}
```

`owner.role` 按记录中的学生／本地账号关联区分，姓名和账号取自对应人员档案。整室记录包含用途及参与者快照。`can_cancel` 表示该条预约仍在开始前、已确认且没有使用登记。管理员撤销的记录包含 `cancellation.actor`，保存撤销时的管理员身份。旧记录缺失的取消信息保留空值。

未登录为 401，非管理员、当前角色失效或无目标实验室权限为 403，即使筛选无结果也须通过授权检查。ID、日期或状态格式无效为 400，数据库不可用为 503。客户端传入其他人员、角色或实验室查询参数不改变管理范围。

### 管理员撤销单条预约（T-029）

`POST /api/admin/labs/{id}/reservations/{reservation}/cancel` 接受 `{"reason":"调整教学安排"}`。仅当前有该实验室管理权限的管理员可撤销，原因须为 1—5000 字符。成功释放该条预约的占用，记录撤销者、原因和北京时间，并在预约人的 `notifications` 添加 `source: "administrator"` 的取消通知。

无管理权限返回 403，预约不存在或不属于本实验室返回 404，已到开始时间或已登记使用返回 409。重复撤销已取消的记录返回 200，保留首次取消信息。

## 本人取消预约（PB-06）

`POST /api/reservations/{id}/cancel` 接受 JSON 对象 `{}` 或 `{"reason":"实验安排调整"}`。仅学生和教师可以取消本人预约，负责人由会话确定。服务端要求开始时间仍在未来且没有使用登记；开始时间按北京时间解释。

成功返回：

```json
{"message":"预约已取消，相关占用已释放。","reservation":{"id":"42","status":"cancelled"}}
```

取消原因去除首尾空白，未填时保存“本人取消预约”。保留预约及取消信息，整室取消释放全部占用；本人记录和管理安排刷新后均读取同一处理结果。重复请求返回 200，并保留首次来源、原因及时间，包括原先由系统或管理员取消的记录。

未登录为 401，管理员为 403，他人或不存在的记录统一为 404；ID 或 JSON 格式无效、原因不是字符串时为 400，预约已开始或已登记使用为 409，数据库失败为 503。失去准入或设备资格不妨碍本人释放尚未开始的预约。结果不确定时先刷新记录，客户端不自动重试。预约取消与使用登记通过预约行锁及数据库约束互斥，已取消记录不能再登记使用。

## 本人改约（T-033）

`POST /api/reservations/{id}/reschedule` 接受 `{"date":"2030-06-01","start_minute":540,"end_minute":600}`。仅预约本人可调整尚未开始且未登记使用的有效预约。服务端沿用原资源校验准入、资格及新时段，并在同一事务更新原记录的日期和起止分钟。成功返回 200 和 `message`；预约编号、用途和参与者沿用原记录。

参数无效返回 400，未登录返回 401，无权限返回 403，他人或不存在的记录返回 404，状态、开放时间或占用冲突返回 409，数据库失败返回 503。新时段校验失败时原预约仍有效。
