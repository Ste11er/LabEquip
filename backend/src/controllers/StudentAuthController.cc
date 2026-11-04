#include "StudentAuthController.h"
#include "services/PasswordVerifier.h"

#include <drogon/drogon.h>
#include <trantor/utils/ConcurrentTaskQueue.h>
#include <algorithm>
#include <cctype>

namespace lab
{
namespace
{
using Callback = std::function<void(const drogon::HttpResponsePtr &)>;

void respond(const Callback &callback, int status, const Json::Value &body)
{
    auto response = drogon::HttpResponse::newHttpJsonResponse(body);
    response->setStatusCode(static_cast<drogon::HttpStatusCode>(status));
    response->addHeader("Cache-Control", "no-store");
    callback(response);
}

void error(const Callback &callback, int status, const std::string &message)
{
    Json::Value body;
    body["message"] = message;
    respond(callback, status, body);
}

class StudentAuth : public std::enable_shared_from_this<StudentAuth>
{
  public:
    drogon::orm::DbClientPtr database;
    std::string adapterUrl;
    std::string secret;
    trantor::ConcurrentTaskQueue passwords{2, "local-passwords"};

    void callAdapter(const std::string &path, const Json::Value &body,
                     std::function<void(int, const Json::Value &)> callback)
    {
        auto client = drogon::HttpClient::newHttpClient(adapterUrl);
        auto request = drogon::HttpRequest::newHttpJsonRequest(body);
        request->setMethod(drogon::Post);
        request->setPath(path);
        request->addHeader("Authorization", "Bearer " + secret);
        client->sendRequest(request, [client, callback](drogon::ReqResult result,
                                                      const drogon::HttpResponsePtr &response) {
            if (result != drogon::ReqResult::Ok || !response || !response->getJsonObject())
            {
                Json::Value failure;
                failure["message"] = "校园认证服务暂不可用，请稍后重新登录。";
                callback(503, failure);
                return;
            }
            callback(static_cast<int>(response->statusCode()), *response->getJsonObject());
        }, 45.0);
    }

    void cancelPending(const drogon::SessionPtr &session)
    {
        auto challenge = session->get<std::string>("student_challenge");
        session->erase("student_challenge");
        if (!challenge.empty())
        {
            Json::Value body;
            body["challenge"] = challenge;
            callAdapter("/cancel", body, [](int, const Json::Value &) {});
        }
    }

    void authenticate(const drogon::HttpRequestPtr &request, Callback callback, bool verify)
    {
        const auto session = request->session();
        session->erase("user");
        const auto body = request->getJsonObject();
        const auto valid = [&body](const char *key) {
            return body && body->isObject() && (*body)[key].isString() &&
                   !(*body)[key].asString().empty();
        };
        Json::Value payload;
        if (verify)
        {
            const auto challenge = session->get<std::string>("student_challenge");
            if (!valid("code") || challenge.empty())
            {
                error(callback, 400, "请重新登录后填写验证码。");
                return;
            }
            session->erase("student_challenge");
            payload["challenge"] = challenge;
            payload["code"] = (*body)["code"];
        }
        else
        {
            cancelPending(session);
            if (!valid("account") || !valid("password"))
            {
                error(callback, 400, "请输入校园账号和密码。");
                return;
            }
            payload["account"] = (*body)["account"];
            payload["password"] = (*body)["password"];
        }

        auto self = shared_from_this();
        callAdapter(verify ? "/verify" : "/login", payload,
                    [self, session, callback](int status, const Json::Value &result) {
            if (status != 200)
            {
                respond(callback, status, result);
                return;
            }
            if (result["status"] == "mfa_required" && result["challenge"].isString())
            {
                session->changeSessionIdToClient();
                session->insert("student_challenge", result["challenge"].asString());
                Json::Value body;
                body["status"] = "mfa_required";
                body["expires_in"] = result["expires_in"];
                respond(callback, 200, body);
                return;
            }
            if (result["status"] != "authenticated" || !result["campus_id"].isString() ||
                result["campus_id"].asString().empty() || !result["name"].isString())
            {
                error(callback, 502, "校园认证返回的身份信息不完整。");
                return;
            }
            self->database->execSqlAsync(
                "INSERT INTO students(campus_id, name) VALUES($1, $2) "
                "ON CONFLICT(campus_id) DO UPDATE SET name=EXCLUDED.name, last_login_at=now() "
                "RETURNING id, campus_id, name",
                [session, callback](const drogon::orm::Result &rows) {
                    Json::Value student;
                    student["id"] = rows[0]["id"].as<std::string>();
                    student["campus_id"] = rows[0]["campus_id"].as<std::string>();
                    student["name"] = rows[0]["name"].as<std::string>();
                    student["role"] = "student";
                    session->changeSessionIdToClient();
                    session->insert("user", student);
                    Json::Value body;
                    body["status"] = "authenticated";
                    body["user"] = student;
                    respond(callback, 200, body);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "无法保存本地学生身份，请稍后重新登录。");
                }, result["campus_id"].asString(), result["name"].asString());
        });
    }

    void authenticateLocal(const drogon::HttpRequestPtr &request, Callback callback)
    {
        auto session = request->session();
        session->erase("user");
        cancelPending(session);
        const auto body = request->getJsonObject();
        if (!body || !body->isObject() || !(*body)["account"].isString() ||
            (*body)["account"].asString().empty() || !(*body)["password"].isString() ||
            (*body)["password"].asString().empty() || (*body)["password"].asString().size() > 1024)
        {
            error(callback, 400, "请输入本地账号和密码（密码最多 1024 个 UTF-8 字节）。");
            return;
        }
        auto self = shared_from_this();
        database->execSqlAsync(
            "SELECT id, account, name, role, password_salt, password_hash FROM local_accounts WHERE account=$1",
            [self, session, callback, password = (*body)["password"].asString()](const drogon::orm::Result &rows) {
                if (rows.empty())
                {
                    error(callback, 401, "账号或密码错误。");
                    return;
                }
                Json::Value user;
                user["id"] = rows[0]["id"].as<std::string>();
                user["account"] = rows[0]["account"].as<std::string>();
                user["name"] = rows[0]["name"].as<std::string>();
                user["role"] = rows[0]["role"].as<std::string>();
                auto salt = rows[0]["password_salt"].as<std::string>();
                auto digest = rows[0]["password_hash"].as<std::string>();
                self->passwords.runTaskInQueue([self, session, callback, user, salt, digest, password] {
                    if (!verifyLocalPassword(password, salt, digest))
                    {
                        error(callback, 401, "账号或密码错误。");
                        return;
                    }
                    self->database->execSqlAsync(
                        "UPDATE local_accounts SET last_login_at=now() WHERE id=$1",
                        [session, callback, user](const drogon::orm::Result &) {
                            session->changeSessionIdToClient();
                            session->insert("user", user);
                            Json::Value result;
                            result["status"] = "authenticated";
                            result["user"] = user;
                            respond(callback, 200, result);
                        },
                        [callback](const drogon::orm::DrogonDbException &) {
                            error(callback, 503, "无法更新本地账号，请稍后重试。");
                        }, user["id"].asString());
                });
            },
            [callback](const drogon::orm::DrogonDbException &) {
                error(callback, 503, "本地账号服务暂不可用。");
            }, (*body)["account"].asString());
    }

    void managedLabs(const drogon::HttpRequestPtr &request, Callback callback,
                     const std::string &labId = "")
    {
        const auto user = request->session()->get<Json::Value>("user");
        if (user.isNull())
        {
            error(callback, 401, "请先登录。");
            return;
        }
        if (user["role"] != "administrator")
        {
            error(callback, 403, "仅实验室管理员可以访问。");
            return;
        }
        if (!labId.empty() && (labId.size() > 18 ||
            !std::all_of(labId.begin(), labId.end(), [](unsigned char c) { return std::isdigit(c); })))
        {
            error(callback, 400, "实验室编号无效。");
            return;
        }
        std::string sql = "SELECT l.id, l.code, l.name FROM laboratories l "
                          "JOIN administrator_labs m ON m.lab_id=l.id "
                          "JOIN local_accounts a ON a.id=m.account_id "
                          "WHERE a.id=$1 AND a.role='administrator'";
        if (!labId.empty()) sql += " AND l.id=$2";
        sql += " ORDER BY l.code";
        auto success = [callback, labId](const drogon::orm::Result &rows) {
            if (!labId.empty() && rows.empty())
            {
                error(callback, 403, "无权访问该实验室。");
                return;
            }
            Json::Value labs(Json::arrayValue);
            for (const auto &row : rows)
            {
                Json::Value lab;
                lab["id"] = row["id"].as<std::string>();
                lab["code"] = row["code"].as<std::string>();
                lab["name"] = row["name"].as<std::string>();
                labs.append(lab);
            }
            Json::Value result;
            if (labId.empty()) result["laboratories"] = labs;
            else result["laboratory"] = labs[0];
            respond(callback, 200, result);
        };
        auto failure = [callback](const drogon::orm::DrogonDbException &) {
            error(callback, 503, "实验室权限服务暂不可用。");
        };
        if (labId.empty()) database->execSqlAsync(sql, success, failure, user["id"].asString());
        else database->execSqlAsync(sql, success, failure, user["id"].asString(), labId);
    }
};
}

void registerStudentAuthController(const drogon::orm::DbClientPtr &database,
                                   const std::string &adapterUrl,
                                   const std::string &adapterSecret)
{
    auto auth = std::make_shared<StudentAuth>();
    auth->database = database;
    auth->adapterUrl = adapterUrl;
    auth->secret = adapterSecret;
    drogon::app().registerHandler("/api/auth/local/login",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback) {
            auth->authenticateLocal(request, std::move(callback));
        }, {drogon::Post});
    drogon::app().registerHandler("/api/admin/labs",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback) {
            auth->managedLabs(request, std::move(callback));
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            auth->managedLabs(request, std::move(callback), id);
        }, {drogon::Get});
    drogon::app().registerHandler("/api/auth/student/login",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback) {
            auth->authenticate(request, std::move(callback), false);
        }, {drogon::Post});
    drogon::app().registerHandler("/api/auth/student/verify",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback) {
            auth->authenticate(request, std::move(callback), true);
        }, {drogon::Post});
    drogon::app().registerHandler("/api/auth/me",
        [](const drogon::HttpRequestPtr &request, Callback &&callback) {
            const auto user = request->session()->get<Json::Value>("user");
            if (user.isNull())
            {
                error(callback, 401, "请先登录。");
                return;
            }
            Json::Value body;
            body["user"] = user;
            respond(callback, 200, body);
        }, {drogon::Get});
    drogon::app().registerHandler("/api/auth/logout",
        [auth](const drogon::HttpRequestPtr &request, Callback &&callback) {
            auth->cancelPending(request->session());
            request->session()->clear();
            request->session()->changeSessionIdToClient();
            Json::Value body;
            body["status"] = "logged_out";
            respond(callback, 200, body);
        }, {drogon::Post});
}
}
