#include "AcceptanceController.h"

#include <drogon/drogon.h>
#include <algorithm>
#include <cctype>
#include <sstream>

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

bool validId(const std::string &id)
{
    return !id.empty() && id.size() <= 18 &&
        std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); });
}

void reviewRequest(const drogon::orm::DbClientPtr &database,
                   const drogon::HttpRequestPtr &request, Callback callback,
                   const std::string &id, const std::string &labId, std::string operation)
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { error(callback, 401, "请先登录。"); return; }
    if (!labId.empty() && user["role"] != "administrator")
    { error(callback, 403, "仅管理员可以访问管理验收接口。"); return; }
    if ((!id.empty() && !validId(id)) || (!labId.empty() && !validId(labId)))
    { error(callback, 400, "使用或实验室编号无效。"); return; }
    Json::Value data(Json::objectValue);
    if (request->method() == drogon::Post)
    {
        const auto body = request->getJsonObject();
        if (!body || !body->isObject()) { error(callback, 400, "请提交 JSON 对象。"); return; }
        data = *body;
        if (operation == "review")
        {
            if (!data["action"].isString()) { error(callback, 400, "请选择验收操作。"); return; }
            operation = data["action"].asString();
            if (operation != "accept" && operation != "rectify" && operation != "assign" && operation != "recheck")
            { error(callback, 400, "未知验收操作。"); return; }
        }
        else data["rectification_id"] = id;
    }
    auto success = [callback](const drogon::orm::Result &rows) {
        if (rows.empty()) { error(callback, 404, "未找到该整改任务。"); return; }
        Json::Value result;
        Json::CharReaderBuilder reader;
        std::string errors;
        std::istringstream stream(rows[0]["result"].as<std::string>());
        Json::parseFromStream(reader, stream, &result, &errors);
        const auto status = result["http_status"].asInt();
        result.removeMember("http_status");
        result["timezone"] = "Asia/Shanghai";
        respond(callback, status, result);
    };
    auto failure = [callback](const drogon::orm::DrogonDbException &) {
        error(callback, 503, "验收服务暂不可用，请先读取原记录确认结果。");
    };
    Json::StreamWriterBuilder writer;
    writer["indentation"] = "";
    const auto role = user["role"].asString();
    const auto actorId = user["id"].asString();
    if (operation == "managed")
        database->execSqlAsync("SELECT managed_usage_reviews($1,$2,$3)::text AS result",
            success, failure, actorId, labId, request->getParameter("status"));
    else if (operation == "assigned")
        database->execSqlAsync("SELECT assigned_usage_rectifications($1,$2)::text AS result",
            success, failure, role, actorId);
    else if (operation == "result")
        database->execSqlAsync(R"SQL(
            SELECT review_usage(u.reservation_id,NULL,$1,$2,'result',$3::jsonb)::text AS result
            FROM usage_rectifications r JOIN usage_records u ON u.id=r.usage_id WHERE r.id=$4
        )SQL", success, failure, role, actorId, Json::writeString(writer, data), id);
    else
        database->execSqlAsync("SELECT review_usage($1,NULLIF($2,'')::bigint,$3,$4,$5,$6::jsonb)::text AS result",
            success, failure, id, labId, role, actorId, operation, Json::writeString(writer, data));
}
}

void registerAcceptanceController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/admin/labs/{1}/handovers",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string labId) {
            reviewRequest(database, request, std::move(callback), "", labId, "managed");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/reservations/{1}/acceptance",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            reviewRequest(database, request, std::move(callback), id, "", "overview");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/handovers/{2}/review",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string labId, std::string id) {
            reviewRequest(database, request, std::move(callback), id, labId, "review");
        }, {drogon::Post});
    drogon::app().registerHandler("/api/rectifications/me",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            reviewRequest(database, request, std::move(callback), "", "", "assigned");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/rectifications/{1}/result",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            reviewRequest(database, request, std::move(callback), id, "", "result");
        }, {drogon::Post});
}
}
