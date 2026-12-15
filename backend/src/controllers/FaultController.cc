#include "FaultController.h"

#include <drogon/drogon.h>
#include <algorithm>
#include <cctype>
#include <sstream>

namespace lab
{
namespace
{
using Callback = std::function<void(const drogon::HttpResponsePtr &)>;

void reply(const Callback &callback, int status, const Json::Value &body)
{
    auto response = drogon::HttpResponse::newHttpJsonResponse(body);
    response->setStatusCode(static_cast<drogon::HttpStatusCode>(status));
    response->addHeader("Cache-Control", "no-store");
    callback(response);
}

void fail(const Callback &callback, int status, const std::string &message)
{
    Json::Value body;
    body["message"] = message;
    reply(callback, status, body);
}

bool validId(const std::string &id)
{
    return !id.empty() && id.size() <= 18 && id[0] != '0' &&
        std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); });
}

void faultRequest(const drogon::orm::DbClientPtr &database,
                  const drogon::HttpRequestPtr &request, Callback callback,
                  const std::string &id, const std::string &lab, const std::string &operation)
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { fail(callback, 401, "请先登录。"); return; }
    if (!lab.empty() && user["role"] != "administrator")
    { fail(callback, 403, "仅管理员可以访问管理故障接口。"); return; }
    if ((!id.empty() && !validId(id)) || (!lab.empty() && !validId(lab)))
    { fail(callback, 400, "故障或实验室编号无效。"); return; }
    Json::Value data(Json::objectValue);
    if (request->method() == drogon::Post)
    {
        const auto body = request->getJsonObject();
        if (!body || !body->isObject()) { fail(callback, 400, "请提交 JSON 对象。"); return; }
        data = *body;
    }
    else data["status"] = request->getParameter("status");
    auto success = [callback, operation](const drogon::orm::Result &rows) {
        if (rows.empty()) { fail(callback, 404, "未找到该故障照片。"); return; }
        Json::Value result;
        Json::CharReaderBuilder reader;
        std::string errors;
        std::istringstream stream(rows[0]["result"].as<std::string>());
        Json::parseFromStream(reader, stream, &result, &errors);
        if (operation == "download")
        {
            auto response = drogon::HttpResponse::newHttpResponse();
            response->setBody(drogon::utils::base64Decode(result["content"].asString()));
            response->setContentTypeString(result["content_type"].asString());
            response->addHeader("Cache-Control", "no-store");
            response->addHeader("X-Content-Type-Options", "nosniff");
            callback(response);
            return;
        }
        const auto status = result["http_status"].asInt();
        result.removeMember("http_status");
        result["timezone"] = "Asia/Shanghai";
        reply(callback, status, result);
    };
    auto failure = [callback](const drogon::orm::DrogonDbException &) {
        fail(callback, 503, "故障服务暂不可用，请先读取原记录确认结果。");
    };
    const auto role = user["role"].asString();
    const auto actor = user["id"].asString();
    if (operation == "download")
        database->execSqlAsync(R"SQL(
            SELECT jsonb_build_object('content',encode(a.content,'base64'),'content_type',a.content_type)::text AS result
            FROM fault_attachments a JOIN resource_faults f ON f.id=a.fault_id
            WHERE a.id=$1 AND usage_review_person($2,$3,f.laboratory_id) IS NOT NULL AND
                ((f.reporter->>'role'=$2 AND f.reporter->>'id'=$3::text) OR $2='administrator')
        )SQL", success, failure, id, role, actor);
    else
    {
        Json::StreamWriterBuilder writer;
        writer["indentation"] = "";
        database->execSqlAsync("SELECT manage_fault(NULLIF($1,'')::bigint,NULLIF($2,'')::bigint,$3,$4,$5,$6::jsonb)::text AS result",
            success, failure, id, lab, role, actor, operation, Json::writeString(writer, data));
    }
}
}

void registerFaultController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/faults",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            faultRequest(database, request, std::move(callback), "", "", "create");
        }, {drogon::Post});
    drogon::app().registerHandler("/api/faults/me",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            faultRequest(database, request, std::move(callback), "", "", "mine");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/faults/{1}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            faultRequest(database, request, std::move(callback), id, "", "overview");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/faults/{1}/attachments",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            faultRequest(database, request, std::move(callback), id, "", "attachment");
        }, {drogon::Post});
    drogon::app().registerHandler("/api/fault-attachments/{1}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            faultRequest(database, request, std::move(callback), id, "", "download");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/faults",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string lab) {
            faultRequest(database, request, std::move(callback), "", lab, "managed");
        }, {drogon::Get});
    for (const auto &operation : {"impact", "verify", "handling", "start", "repair", "repair-review", "archive"})
        drogon::app().registerHandler(std::string("/api/admin/labs/{1}/faults/{2}/") + operation,
            [database, operation = std::string(operation)](const drogon::HttpRequestPtr &request, Callback &&callback,
                                                         std::string lab, std::string id) {
                faultRequest(database, request, std::move(callback), id, lab, operation);
            }, {std::string(operation) == "impact" ? drogon::Get : drogon::Post});
}
}
