# 学生认证接口

浏览器与后端同源访问，响应均为 JSON 且不缓存。登录态由 HttpOnly、SameSite=Strict 的 `LAB_SESSION` Cookie 管理；前端请求携带 Cookie，不保存令牌。以下接口实现 PB-01。

| 方法与路径 | 请求 | 成功响应 |
| --- | --- | --- |
| `POST /api/auth/student/login` | `{"account":"校园账号","password":"校园密码"}` | `{"status":"authenticated","user":{"id":"本地ID","campus_id":"学号","name":"姓名","role":"student"}}` |
| 同上，校园要求短信验证 | 同上 | `{"status":"mfa_required","expires_in":300}`，此时尚未登录 |
| `POST /api/auth/student/verify` | `{"code":"短信验证码"}` | 认证成功响应同登录；验证状态绑定当前 Cookie，不接受浏览器指定的验证标识 |
| `GET /api/auth/me` | 无 | `{"user":{"id":"本地ID","campus_id":"学号","name":"姓名","role":"student"}}` |
| `POST /api/auth/logout` | `{}` | `{"status":"logged_out"}`，同时清除待完成的短信认证 |

错误响应统一为 `{"message":"可展示的错误提示"}`。

| HTTP 状态 | 含义 |
| --- | --- |
| 400 | 请求缺少必要字段，或没有当前会话对应的短信验证流程 |
| 401 | 登录或验证码失败，或读取身份时尚未登录 |
| 403 | 校园返回的身份不属于学生 |
| 410 | 短信验证已过期或已使用，需重新输入账号密码 |
| 502 | 校园身份信息不完整，无法建立本地身份 |
| 503 | 认证服务、上游接口或本地数据库暂不可用 |

认证成功不自动授予实验室准入或设备资格。学生账号以校园认证返回的学号作为唯一关联键，重复登录更新姓名和最后登录时间。本地数据库仅保存学生档案，不保存校园密码、短信验证码及校园令牌。仅在本地身份写入成功后建立会话。

## 本机认证适配

Python 适配服务内部提供 `/login`、`/verify`、`/cancel` 三个 POST 接口，仅监听 `127.0.0.1:8081`，要求 `Authorization: Bearer <LAB_AUTH_SECRET>`。C++ 后端保管内部验证标识，不向浏览器返回。适配服务没有用户档案或持久会话，短信等待最多 5 分钟。

ZZU.Py 依赖固定在 `requirements.txt` 指定的提交，认证调用按该版本的 `CASClient.mfa.is_required()`、`send_sms()`、`verify_sms()`、`login()` 和 `get_user_info()` 接口完成。来源：[上游认证实现](https://github.com/Illustar0/ZZU.Py/blob/a9bd49a0b25879e87ce7eaf883559d434fef6a81/zzupy/app/auth.py)。
