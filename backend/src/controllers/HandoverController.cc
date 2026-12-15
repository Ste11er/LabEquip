#include "HandoverController.h"
#include "lib/Date.h"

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

void handoverRequest(const drogon::orm::DbClientPtr &database,
                     const drogon::HttpRequestPtr &request, Callback callback,
                     const std::string &id, const std::string &operation, bool configuration = false)
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { fail(callback, 401, "请先登录。"); return; }
    if ((configuration || operation == "equipment-checks") && user["role"] != "administrator")
    { fail(callback, 403, "仅管理员可以访问实验室检查。"); return; }
    if (id.empty() || id.size() > 18 ||
        !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); }))
    { fail(callback, 400, "记录编号无效。"); return; }
    Json::Value body(Json::objectValue);
    if (request->method() == drogon::Post)
    {
        const auto data = request->getJsonObject();
        if (!data || !data->isObject()) { fail(callback, 400, "请提交 JSON 对象。"); return; }
        body = *data;
    }
    auto success = [callback, operation](const drogon::orm::Result &rows) {
        if (rows.empty()) { fail(callback, 404, "未找到该照片。"); return; }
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
        fail(callback, 503, "结束检查服务暂不可用，请先读取原记录再重试。");
    };
    Json::StreamWriterBuilder writer;
    writer["indentation"] = "";
    if (operation == "equipment-checks")
    {
        const auto equipment = request->getParameter("equipment_id");
        const auto from = request->getParameter("from");
        const auto to = request->getParameter("to");
        if (!validDateRange(from, to))
        { fail(callback, 400, "请输入有效的 YYYY-MM-DD 日期，起始日期须早于或等于截止日期。"); return; }
        if (!equipment.empty() && (equipment.size() > 18 || equipment.front() == '0' ||
            !std::all_of(equipment.begin(), equipment.end(), [](unsigned char c) { return std::isdigit(c); })))
        { fail(callback, 400, "设备编号无效。"); return; }
        database->execSqlAsync(
            "SELECT equipment_check_overview($1,$2,NULLIF($3,'')::bigint,NULLIF($4,'')::date,NULLIF($5,'')::date)::text AS result",
            success, failure, user["id"].asString(), id, equipment, from, to);
    }
    else if (operation == "incoming")
    {
        std::string source;
        if (request->method() == drogon::Post)
        {
            if (body["source_reservation_id"].isString()) source = body["source_reservation_id"].asString();
            if (source.empty() || source.size() > 18 ||
                !std::all_of(source.begin(), source.end(), [](unsigned char c) { return std::isdigit(c); }))
            { fail(callback, 400, "交接预约编号无效。"); return; }
        }
        database->execSqlAsync("SELECT receive_usage_handover($1,$2,$3,NULLIF($4,'')::bigint)::text AS result",
            success, failure, id, user["role"].asString(), user["id"].asString(), source);
    }
    else if (configuration)
        database->execSqlAsync("SELECT configure_usage_checklist($1,$2,$3,$4::jsonb)::text AS result",
            success, failure, user["id"].asString(), id, request->method() == drogon::Post,
            Json::writeString(writer, body));
    else if (operation == "download")
        database->execSqlAsync(R"SQL(
            SELECT jsonb_build_object('content',encode(a.content,'base64'),'content_type',a.content_type)::text AS result
            FROM usage_attachments a JOIN usage_records u ON u.id=a.usage_id
            JOIN reservations b ON b.id=u.reservation_id LEFT JOIN equipment e ON e.id=b.equipment_id
            WHERE a.id=$1 AND (
                ($2='student' AND b.student_id=$3 AND EXISTS(SELECT 1 FROM students WHERE id=$3)) OR
                ($2='teacher' AND b.local_account_id=$3 AND EXISTS(SELECT 1 FROM local_accounts WHERE id=$3 AND role='teacher')) OR
                ($2='administrator' AND can_manage_lab($3,COALESCE(b.laboratory_id,e.laboratory_id))))
        )SQL", success, failure, id, user["role"].asString(), user["id"].asString());
    else
        database->execSqlAsync("SELECT usage_handover($1,$2,$3,$4,$5::jsonb)::text AS result",
            success, failure, id, user["role"].asString(), user["id"].asString(), operation,
            Json::writeString(writer, body));
}
}

void registerHandoverController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/admin/labs/{1}/equipment-checks",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            handoverRequest(database, request, std::move(callback), id, "equipment-checks");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/usage-checklist",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            handoverRequest(database, request, std::move(callback), id, "configuration", true);
        }, {drogon::Get, drogon::Post});
    drogon::app().registerHandler("/api/reservations/{1}/handover",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            handoverRequest(database, request, std::move(callback), id,
                request->method() == drogon::Post ? "submit" : "overview");
        }, {drogon::Get, drogon::Post});
    for (const auto &action : {"end", "refresh-transfer", "incoming"})
        drogon::app().registerHandler(std::string("/api/reservations/{1}/handover/") + action,
            [database, action = std::string(action)](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
                handoverRequest(database, request, std::move(callback), id, action);
            }, std::string(action) == "incoming" ? std::vector<drogon::internal::HttpConstraint>{drogon::Get, drogon::Post}
                                                : std::vector<drogon::internal::HttpConstraint>{drogon::Post});
    drogon::app().registerHandler("/api/reservations/{1}/handover/attachments",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            handoverRequest(database, request, std::move(callback), id, "attachment");
        }, {drogon::Post});
    drogon::app().registerHandler("/api/usage-attachments/{1}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            handoverRequest(database, request, std::move(callback), id, "download");
        }, {drogon::Get});
}
}
